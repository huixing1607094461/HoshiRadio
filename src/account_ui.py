"""The optional station identity is separate from local study and Bilibili."""
from functools import partial
from queue import Empty, Queue
from threading import Thread
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QFrame, QLineEdit, QMessageBox, QScrollArea,
                               QVBoxLayout, QHBoxLayout, QWidget)

from auth365 import AccountError, AuthService, Expired, EXPIRED, valid_email
from design import button, label, panel, row
from twilight import Landscape, icon


def _worker(task, channel):
    try:
        channel.put(task())
    except AccountError as exc:
        channel.put(type(exc)(str(exc)))
    except Exception:
        channel.put(AccountError('账号请求未完成，请稍后再试。'))


def run_request(parent, task, done):
    """No Qt objects on the worker. Destroying the dialog discards late replies."""
    channel = Queue()
    timer = QTimer(parent)
    deadline = time.monotonic() + 20

    def poll():
        try:
            result = channel.get_nowait()
        except Empty:
            if time.monotonic() < deadline:
                return
            result = AccountError('请求超时，请稍后再试。')
        timer.stop()
        timer.deleteLater()
        done(result)

    timer.timeout.connect(poll)
    timer.start(80)
    Thread(target=_worker, args=(task, channel), daemon=True).start()


class AccountDialog(QDialog):
    def __init__(self, page, register=False):
        super().__init__(page)
        self.page = page
        self.register = register
        self.session = page.session
        self.busy = False
        self.sent_to = ''
        self.setAttribute(Qt.WA_DeleteOnClose)
        action = '保存昵称' if self.session else '注册并登录' if register else '登录'
        self.setWindowTitle('账号设置' if self.session else action + '放送部')
        self.setFixedWidth(450)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 24, 24, 22)
        box.setSpacing(12)
        box.addWidget(label(self.windowTitle(), 'title'))
        box.addWidget(label(page.service.host, 'muted'))
        if self.session:
            box.addWidget(label('登录邮箱    ' + self.session.masked))
            self.nickname = QLineEdit(self.session.nickname)
            self.nickname.setAccessibleName('昵称')
            self.nickname.setPlaceholderText('填写昵称，最多 20 个字')
            self.nickname.setMaxLength(20)
            box.addWidget(self.nickname)
            info = '昵称将保存到放送部账号。登录仅本次运行有效，过期需重新验证。'
        else:
            self.email = QLineEdit()
            self.email.setPlaceholderText('输入邮箱地址')
            self.email.setAccessibleName('邮箱')
            self.email.setMaxLength(254)
            self.email.textChanged.connect(self.changed)
            self.send = button('发送验证码', self.request_code)
            row(box, self.email, self.send)
            self.code = QLineEdit()
            self.code.setPlaceholderText('邮件中的数字验证码')
            self.code.setAccessibleName('邮箱验证码')
            self.code.setMaxLength(10)
            self.code.setEchoMode(QLineEdit.Password)
            self.code.setEnabled(False)
            box.addWidget(self.code)
            info = ('新邮箱将创建账号。已有账号验证后进入原账号。' if register else
                    '仅登录已有账号。首次使用请先注册。')
            info += '邮箱和验证码仅提交给上方 Supabase 服务。登录仅本次运行有效，同一安装目录共用学习库。'
            self.clock = QTimer(self)
            self.clock.timeout.connect(self.update_buttons)
            self.clock.start(500)
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        tip = label(info, 'muted')
        tip.setWordWrap(True)
        box.addWidget(tip)
        box.addWidget(self.message)
        self.submit = button(action, self.finish, 'go')
        cancel = button('取消', self.reject, 'ghost')
        row(box, None, cancel, self.submit)
        self.update_buttons()

    def changed(self):
        self.sent_to = ''
        self.code.clear()
        self.message.clear()
        self.update_buttons()

    def update_buttons(self):
        if self.session:
            self.nickname.setEnabled(not self.busy)
            self.submit.setEnabled(not self.busy)
            return
        seconds = max(0, int(self.page.resend_at - time.monotonic() + .99))
        self.send.setText(f'{seconds} 秒后重发' if seconds else '重新发送' if self.sent_to else '发送验证码')
        self.send.setEnabled(not seconds and not self.busy)
        self.email.setEnabled(not self.busy)
        self.code.setEnabled(bool(self.sent_to) and not self.busy)
        self.submit.setEnabled(self.code.isEnabled())

    def start(self, task):
        self.busy = True
        self.message.setText('正在连接账号服务…')
        self.update_buttons()
        run_request(self, task, self.receive)

    def request_code(self):
        email = self.email.text().strip()
        if not valid_email(email):
            self.message.setText('请先填写有效的邮箱地址。')
            return
        self.code.clear()
        self.page.resend_at = time.monotonic() + 60
        self.start(partial(self.page.service.send_code, email, self.register))

    def finish(self):
        if self.session:
            self.start(partial(self.page.service.rename, self.session, self.nickname.text().strip()))
        elif self.sent_to:
            self.start(partial(self.page.service.verify, self.sent_to, self.code.text()))
            self.code.clear()

    def receive(self, result):
        if not self.isVisible():
            return
        self.busy = False
        if isinstance(result, Expired):
            self.page.set_session(None, EXPIRED)
            self.reject()
            return
        if isinstance(result, AccountError):
            self.message.setText(str(result))
        elif result is None:
            self.sent_to = self.email.text().strip()
            self.message.setText('请查看收件箱或垃圾邮件，并在这里填写验证码。')
        else:
            self.page.set_session(result, '昵称已保存' if self.session else '已登录放送部')
            self.accept()
            return
        self.update_buttons()
        if not self.session and self.sent_to:
            self.code.setFocus()


def setting(box, title, description, *actions):
    item = QHBoxLayout()
    text = QVBoxLayout()
    text.setSpacing(4)
    text.addWidget(label(title, 'head'))
    hint = label(description, 'muted')
    hint.setWordWrap(True)
    text.addWidget(hint)
    item.addLayout(text, 1)
    for action in actions:
        item.addWidget(action)
    box.addLayout(item)
    return hint


def group(layout, title, symbol):
    frame, box = panel(22, 20)
    glyph = label('')
    glyph.setPixmap(icon(symbol, '#5752c6').pixmap(22, 22))
    row(box, glyph, label(title, 'title'), None)
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet('background:#ececf6')
    box.addWidget(line)
    layout.addWidget(frame, 1)
    return box


class AccountPage(QScrollArea):
    def __init__(self, host, home):
        super().__init__()
        self.host = host
        self.session = None
        self.resend_at = 0
        self.signing_out = False
        self.offline = '服务待接入，可继续离线学习'
        try:
            self.service = AuthService.load(home)
        except AccountError as error:
            self.service = None
            self.offline = str(error)
        self.setWidgetResizable(True)
        view = QWidget()
        self.setWidget(view)
        layout = QVBoxLayout(view)
        layout.setContentsMargins(16, 10, 16, 12)
        layout.setSpacing(16)
        banner = Landscape(wide=True)
        banner.setMinimumHeight(170)
        top = QVBoxLayout(banner)
        top.setContentsMargins(30, 20, 30, 20)
        top.addWidget(label('我的    /    絵星☆放送部', 'heroLabel'))
        self.title = label('', 'heroTitle')
        top.addWidget(self.title)
        self.settings = button('账号设置', self.settings_dialog, 'hero', 'person')
        self.identity = label('', 'white')
        row(top, self.settings, self.identity, None, gap=16)
        layout.addWidget(banner)

        columns = QHBoxLayout()
        columns.setSpacing(16)
        layout.addLayout(columns)
        account = group(columns, '账号与服务', 'person')
        self.login = button('登录', lambda: self.open_form(False), 'go')
        self.register = button('注册', lambda: self.open_form(True))
        self.logout = button('退出登录', self.sign_out)
        self.state = setting(account, '放送部账号', '', self.login, self.register, self.logout)
        setting(account, 'B 站账号', '仅用于节目导入，登录状态独立',
                button('前往节目库', lambda: host.switch('library')))
        setting(account, '隐私说明', '了解联网范围和本机数据存放方式',
                button('查看', self.privacy))

        study = group(columns, '学习设置', 'settings')
        setting(study, '每日目标', '调整学习时长、新词和复习任务',
                button('调整目标', host.today.configure))
        setting(study, '节目与讲解', '导入选项、字幕识别和 AI 讲解服务',
                button('设置', host.options_dialog))
        setting(study, 'AI 用量', '查看请求记录与估算费用，设置预算',
                button('查看用量', host.show_usage))

        data, box = panel(22)
        setting(box, '本机学习备份', '备份课程记录、笔记、收藏与词库。请另存原片，备份中不含账号凭据。',
                button('恢复备份', lambda: host.archive(True), 'ghost'),
                button('备份学习数据', lambda: host.archive(False), '', 'archive'))
        layout.addWidget(data)
        layout.addStretch()
        self.expiry = QTimer(self)
        self.expiry.timeout.connect(self.expire)
        self.refresh()

    def refresh(self):
        logged = self.session is not None
        self.title.setText((self.session.nickname or '放送部成员') if logged else '本机访客')
        self.identity.setText(self.session.masked if logged else '无需登录即可学习，进度保存在这台电脑上')
        self.state.setText('已登录 · 仅本次运行有效' if logged else
                           '使用邮箱验证码登录或注册' if self.service else self.offline)
        self.logout.setVisible(logged)
        for control in (self.login, self.register):
            control.setVisible(not logged)
            control.setEnabled(bool(self.service) and not self.signing_out)
            control.setToolTip('' if self.service else self.offline)

    def set_session(self, session, message):
        self.session = session
        self.expiry.stop()
        if session:
            self.expiry.start(1000)
        if session and time.time() >= session.expires:
            self.expire()
            return
        self.refresh()
        self.host.status.setText(message)

    def expire(self):
        if self.session and time.time() >= self.session.expires:
            self.set_session(None, EXPIRED)

    def open_form(self, register):
        if self.service and not self.signing_out:
            AccountDialog(self, register).open()

    def settings_dialog(self):
        if self.service:
            self.open_form(False)
        else:
            QMessageBox.information(self, '账号设置', self.offline +
                '\n\n当前版本尚未连接放送部账号服务。由发布者配置 Supabase 后，'
                '可以用邮箱验证码注册、登录和修改昵称。\n\n本机学习、备份和 B 站登录均可独立使用。')

    def sign_out(self):
        session = self.session
        if not session:
            return
        self.signing_out = True
        self.set_session(None, '正在结束本次登录…')
        run_request(self, partial(self.service.logout, session), self.signed_out)

    def shutdown(self):
        self.expiry.stop()
        self.session = None
        for dialog in self.findChildren(AccountDialog):
            dialog.reject()
        self.refresh()

    def signed_out(self, result):
        self.signing_out = False
        self.refresh()
        self.host.status.setText('本机已退出，未能确认服务端注销。' if result else '已退出放送部账号')

    def privacy(self):
        QMessageBox.information(self, '隐私说明',
            '放送部账号仅用于身份验证和昵称。邮箱、验证码及昵称提交给发布者配置的 Supabase 项目。'
            '本次登录凭据只在内存中使用，关闭程序或登录过期后需重新验证。\n\n'
            '本机课程、原片、进度与收藏不会随登录上传。切换账号共用本机学习库，退出不会删除或隐藏资料。'
            '共用电脑请分别使用独立安装目录和 Windows 用户。\n\n'
            'B 站登录、下载和 AI 讲解分别使用各自的服务与设置，退出放送部账号不会将它们退出。')
