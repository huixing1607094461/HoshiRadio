"""Per-provider settings protected with Windows DPAPI for the current user."""
import ctypes
import json
import os
from pathlib import Path
import tempfile

from PySide6.QtCore import QTimer

DEFAULTS = (
    ('http://127.0.0.1:11434/v1/chat/completions', 'qwen3:4b', ''),
    ('https://api.deepseek.com/chat/completions', 'deepseek-flash', ''),
    ('', '', ''),
)


class Blob(ctypes.Structure):
    _fields_ = [('size', ctypes.c_uint32), ('data', ctypes.c_void_p)]


def protect(data, *, decrypt=False):
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    call = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    call.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                     ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(Blob)]
    call.restype = ctypes.c_int
    free = ctypes.WinDLL('kernel32').LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buf))
    result = Blob()
    # CRYPTPROTECT_UI_FORBIDDEN, with the default current-user scope.
    if not call(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(result.data, 0, result.size)
        free(result.data)


def settings_path():
    return Path(os.environ['LOCALAPPDATA']) / 'HoshiRadio' / 'teaching.dpapi'


def load_settings(path):
    if not path.is_file():
        return 0, list(DEFAULTS)
    doc = json.loads(protect(path.read_bytes(), decrypt=True))
    if not isinstance(doc, dict):
        raise ValueError()
    active, profiles = doc.get('active'), doc.get('profiles')
    if (type(active) is not int or not 0 <= active < len(DEFAULTS)
            or not isinstance(profiles, list) or len(profiles) != len(DEFAULTS)
            or not all(isinstance(row, list) and len(row) == 3 and
                       all(isinstance(x, str) for x in row) for row in profiles)):
        raise ValueError()
    return active, [tuple(row) for row in profiles]


def save_settings(path, active, profiles):
    payload = protect(json.dumps(dict(active=active, profiles=profiles)).encode())
    path.parent.mkdir(parents=True, exist_ok=True)
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(f.name)
    try:
        with f:
            f.write(payload)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


class TeachingSettings:
    def __init__(self, window, layout, btn):
        self.window = w = window
        self.fields = (w.url, w.model, w.key)
        self.timer = QTimer(w)
        self.timer.setSingleShot(True)
        self.timer.setInterval(650)
        self.timer.timeout.connect(self.flush)
        self.dirty = False
        self.loading = False
        self.failed_read = False
        try:
            self.path = settings_path()
            self.active, self.profiles = load_settings(self.path)
        except (OSError, ValueError, KeyError):
            self.active, self.profiles = 0, list(DEFAULTS)
            self.failed_read = True
            w.status.setText('无法读取旧讲解设置。重新填写后，点「保存设置」可替换旧文件。')
        self.restore()
        w.provider.currentIndexChanged.connect(self.switch)
        w.url.textChanged.connect(self.endpoint_changed)
        for field in self.fields:
            field.textChanged.connect(self.changed)
        w.key.setPlaceholderText('API Key（加密保存）')
        w.key.setToolTip('设置按服务分别保存，改接口地址时清空密钥，避免发给其他地址。')
        layout.addWidget(btn('保存设置', lambda: self.flush(explicit=True)))
        layout.addWidget(btn('清除密钥', self.clear_key))

    def restore(self):
        self.loading = True
        try:
            self.window.provider.setCurrentIndex(self.active)
            for field, value in zip(self.fields, self.profiles[self.active]):
                field.setText(value)
        finally:
            self.loading = False

    def switch(self, index):
        if self.loading or index < 0:
            return
        self.window.auto.setChecked(False)
        self.active = index
        self.restore()
        self.changed()

    def endpoint_changed(self):
        if not self.loading and self.window.key.text():
            self.window.key.setText('')
            self.window.auto.setChecked(False)
            self.window.status.setText('接口地址已更改，请为新地址填写密钥。')

    def changed(self):
        if self.loading:
            return
        self.profiles[self.active] = tuple(field.text().strip() for field in self.fields)
        self.dirty = True
        if not self.failed_read:
            self.timer.start()

    def flush(self, explicit=False):
        self.timer.stop()
        if not explicit and (not self.dirty or self.failed_read):
            return
        try:
            save_settings(self.path, self.active, self.profiles)
        except (OSError, AttributeError, KeyError):
            self.window.status.setText('加密保存失败，当前设置仅在本次运行有效，请检查用户目录权限。')
            self.window.settings_msg.setText(self.window.status.text())
            return
        self.failed_read = self.dirty = False
        if explicit:
            self.window.status.setText('讲解设置已加密保存到当前 Windows 用户。')

        if explicit:
            self.window.settings_msg.setText(self.window.status.text())

    def clear_key(self):
        self.window.key.setText('')
        self.window.auto.setChecked(False)
        self.flush(explicit=True)
        if not self.dirty:
            self.window.status.setText('已清除当前服务的 API Key。')
            self.window.settings_msg.setText(self.window.status.text())
