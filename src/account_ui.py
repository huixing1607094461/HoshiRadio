"""Station account settings and local study profile."""
from dataclasses import replace
from datetime import date
from functools import partial
from html import escape
from math import ceil
import sqlite3
import time

from PySide6.QtCore import QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFileDialog, QFrame, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QHBoxLayout, QWidget)

from account_flow365 import AccountFlow, run_request
from auth365 import (AccountError, AuthService, Expired, PHONE_DISABLED, PHONE_FORMAT,
                     PHONE_LOGIN_DISABLED, REBIND_DISABLED, REBIND_REQUIRED, REBIND_SECONDS,
                     normalize_phone, valid_email)
from avatar365 import AvatarDialog, portrait, read_image
from design import Check, button, label, panel, row
from profiles365 import AVATAR
from today import cards
from today_ui import duration
from twilight import IRIS, Landscape, icon
from update_ui import UpdatePanel

MAINLAND_NOTICE = '当前仅支持中国大陆手机号（+86）。'


class ProfileLabel(QLabel):
    def __init__(self, style):
        super().__init__()
        self.full_text = ''
        self.setTextFormat(Qt.PlainText)
        self.setObjectName(style)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def display(self, value):
        self.full_text = value
        self.setAccessibleName(value)
        self.setToolTip('<span>' + escape(value) + '</span>')
        self.setText(self.fontMetrics().elidedText(value, Qt.ElideRight, self.contentsRect().width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.display(self.full_text)


def confirm_sms(dialog, number, purpose):
    return QMessageBox.question(dialog, '确认发送短信',
        f'向尾号 {number[-4:]} 的手机号发送{purpose}验证码？\n\n'
        '号码将提交给上方 Supabase 项目和短信服务商，发送可能产生费用。'
        '关闭窗口无法撤回已提交的请求。',
        QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes


class CodeDialog(QDialog):
    """One in-flight operation. A changed destination or closed form invalidates its reply."""
    def __init__(self, parent, page):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.page = page
        self.origin = page.session
        self.mainland_only = (page.service.phone_login_enabled is True
                              or page.service.phone_rebind_enabled is True)
        self.dismissed = False
        self.busy = False
        self.sent_to = ''
        self.revision = 0
        self.message = label('', 'muted')
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        self.message.setMinimumHeight(22)

    def check_phone(self, value):
        try:
            number = normalize_phone(value)
        except AccountError:
            number = ''
        if self.mainland_only and not number.startswith('+86'):
            self.message.setText(MAINLAND_NOTICE + '请填写 11 位手机号。')
            return ''
        if not number:
            self.message.setText(PHONE_FORMAT)
        return number

    def add_code(self, box):
        self.code = QLineEdit()
        self.code.setMaxLength(10)
        self.code.setEchoMode(QLineEdit.Password)
        self.code.setInputMethodHints(Qt.ImhDigitsOnly | Qt.ImhSensitiveData)
        box.addWidget(self.code)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.update_buttons)
        self.clock.start(500)

    def current(self):
        return (not self.dismissed and self.isVisible() and not self.page.closed
                and not self.page.expiring and self.page.session is self.origin
                and (self.origin is None or self.origin.expires > time.time()))

    def done(self, result):
        self.dismissed = True
        self.revision += 1
        self.sent_to = ''
        if hasattr(self, 'code'):
            self.clock.stop()
            self.code.clear()
        super().done(result)

    def changed(self):
        self.revision += 1
        self.sent_to = ''
        self.code.clear()
        self.message.clear()
        self.update_buttons()

    def set_cooldown(self, sms):
        if sms:
            self.page.phone_resend_at = time.monotonic() + 60
        else:
            self.page.resend_at = time.monotonic() + 60

    def update_code(self, sms):
        until = self.page.phone_resend_at if sms else self.page.resend_at
        seconds = max(0, ceil(until - time.monotonic()))
        self.send.setText(f'{seconds} 秒后重发' if seconds else '重新发送' if self.sent_to else
                          '发送短信' if sms else '发送邮件')
        self.send.setEnabled(not self.busy and not seconds)
        self.code.setPlaceholderText('短信中的数字验证码' if sms else '邮件中的数字验证码')
        self.code.setAccessibleName('短信验证码' if sms else '邮箱验证码')
        self.code.setEnabled(bool(self.sent_to) and not self.busy)
        self.submit.setEnabled(self.code.isEnabled())

    def start(self, task, timeout=20):
        if self.busy or not self.current():
            return
        self.busy = True
        if hasattr(self, 'code'):
            self.code.clear()
        self.message.setText('正在连接账号服务…')
        self.update_buttons()
        run_request(self, task, partial(self.complete, self.revision), timeout=timeout)

    def complete(self, revision, result):
        if not self.current():
            return
        self.busy = False
        if revision != self.revision:
            self.update_buttons()
            return
        if isinstance(result, Expired):
            self.reject()
            self.page.force_guest()
            return
        self.receive(result)


class PhoneDialog(CodeDialog):
    def __init__(self, settings):
        super().__init__(settings, settings.page)
        self.setObjectName('root')  # Override the account scroll area's transparent child style.
        self.settings = settings
        self.rebind = self.origin.phone_verified
        self.grant = None
        self.deadline = 0
        self.setWindowTitle('换绑手机号' if self.rebind else '绑定手机号')
        self.setFixedWidth(460)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 22)
        box.setSpacing(12)
        self.heading = label('', 'title')
        box.addWidget(self.heading)
        box.addWidget(label(self.page.service.host, 'muted'))
        self.hint = label('', 'muted')
        self.hint.setTextFormat(Qt.PlainText)
        self.hint.setWordWrap(True)
        box.addWidget(self.hint)
        self.number = QLineEdit()
        self.number.setPlaceholderText(('新' if self.rebind else '') +
                                       ('手机号 · 中国大陆 11 位' if self.mainland_only else '手机号 · 大陆可直接填 11 位'))
        self.number.setAccessibleName('新手机号' if self.rebind else '手机号')
        self.number.setMaxLength(40)
        self.send = button('', self.send_code)
        row(box, self.number, self.send)
        self.add_code(box)
        self.number.textChanged.connect(self.changed)
        box.addWidget(self.message)
        self.submit = button('', self.verify, 'go')
        row(box, None, button('取消', self.reject, 'ghost'), self.submit)
        self.update_buttons()

    @property
    def sms(self):
        return not self.rebind or self.grant is not None

    def done(self, result):
        self.grant = None
        super().done(result)

    def changed(self):
        self.grant = None
        super().changed()

    def expired_grant(self):
        if self.grant and time.monotonic() >= self.deadline:
            self.changed()
            self.message.setText(REBIND_REQUIRED)
            return True
        return False

    def update_buttons(self):
        if not self.busy and self.expired_grant():
            return
        if not self.rebind:
            self.heading.setText('首次绑定手机号')
            notice = MAINLAND_NOTICE if self.mainland_only else '中国大陆以外的号码请带 + 和国家或地区码。'
            self.hint.setText(notice + '验证成功后仍可用邮箱登录。')
            self.submit.setText('验证并绑定')
        elif self.sms:
            self.heading.setText('2 / 2    验证新手机号')
            remaining = max(0, ceil(self.deadline - time.monotonic()))
            self.hint.setText(MAINLAND_NOTICE + f'原邮箱验证通过，还剩 {remaining // 60}:{remaining % 60:02d}。'
                              '请确认发送短信并完成验证。修改号码需重新验证邮箱。')
            self.submit.setText('确认换绑')
        else:
            self.heading.setText('1 / 2    验证原邮箱')
            self.hint.setText(MAINLAND_NOTICE + f'原手机号{self.origin.phone_status}。填写新号码后，'
                              f'先向 {self.origin.masked} 获取验证码。此步骤不发送短信。')
            self.submit.setText('验证邮箱')
        self.update_code(self.sms)
        self.number.setEnabled(not self.busy)

    def send_code(self):
        if not self.current() or not self.send.isEnabled() or self.expired_grant():
            return
        number = self.check_phone(self.number.text())
        if not number:
            return
        if self.sms:
            revision = self.revision
            if (not confirm_sms(self, number, '换绑' if self.rebind else '绑定')
                    or revision != self.revision or not self.current() or self.expired_grant()):
                return
            task = (partial(self.page.service.send_rebind_phone, self.grant, number) if self.rebind
                    else partial(self.page.service.send_phone_code, self.origin, number))
        else:
            task = partial(self.page.service.send_rebind_email, self.origin)
        self.set_cooldown(self.sms)
        self.sent_to = ''
        self.start(task, timeout=45)

    def verify(self):
        if not self.current() or self.busy or not self.sent_to or self.expired_grant():
            return
        code = self.code.text()
        if not self.sms:
            self.deadline = time.monotonic() + REBIND_SECONDS
            task = partial(self.page.service.verify_rebind_email, self.origin, code, self.sent_to)
        elif self.rebind:
            task = partial(self.page.service.verify_rebind_phone, self.grant, self.sent_to, code)
        else:
            task = partial(self.page.service.verify_phone, self.origin, self.sent_to, code)
        self.start(task, timeout=55 if self.rebind else 45)

    def rotate(self, active, message):
        previous = self.origin
        self.origin = self.settings.origin = self.settings.session = active
        self.page.persist(active, self.page.remembered, message)
        self.settings.update_buttons()
        if active.token != previous.token:
            run_request(self.page, partial(self.page.service.logout, previous),
                        partial(self.page.phone_session_closed, active))

    def receive(self, result):
        if self.expired_grant():
            return
        if isinstance(result, AccountError):
            if str(result) == REBIND_REQUIRED:
                self.changed()
            self.message.setText(str(result))
        elif result is None:
            self.sent_to = normalize_phone(self.number.text())
            self.message.setText('请填写尾号 ' + self.sent_to[-4:] + ' 收到的验证码。' if self.sms
                                 else '请查看原邮箱，填写邮件中的验证码。')
        elif (result.uid != self.origin.uid or result.email.casefold() != self.origin.email.casefold()
                or result.expires <= time.time()
                or (self.rebind and not result.phone_verified)
                or (not self.sms and result.phone_status != self.origin.phone_status)):
            self.changed()
            self.message.setText('未能确认当前账号，请重新登录后核对。')
        elif not self.sms:
            # Keep the short-lived grant inside this dialog, including when login is remembered.
            self.sent_to = ''
            self.grant = result
            self.rotate(replace(result, _rebind=None), '原邮箱已验证，手机号尚未变更。')
            self.message.setText('请点击「发送短信」验证新号码。')
        else:
            message = '手机号已换绑。' if self.rebind else '手机号已验证并绑定。'
            self.rotate(result, message)
            self.settings.message.setText(message + '仍可使用邮箱登录。')
            self.accept()
            return
        self.update_buttons()
        if self.sent_to:
            self.code.setFocus()


class AccountDialog(CodeDialog):
    def __init__(self, page, register=False, switching=False):
        super().__init__(page, page)
        self.register = register
        self.session = None if switching else page.session
        action = '保存设置' if self.session else '注册并登录' if register else '登录'
        self.setWindowTitle('账号设置' if self.session else '切换账号' if switching else action + '放送部')
        self.setFixedWidth(460)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 22)
        box.setSpacing(12)
        box.addWidget(label(self.windowTitle(), 'title'))
        box.addWidget(label(page.service.host, 'muted'))
        self.remember = Check('在此电脑记住登录')
        self.remember.setChecked(bool(self.session and page.remembered))
        self.tip = label('', 'muted')
        self.tip.setWordWrap(True)
        if self.session:
            mailbox = ProfileLabel('')
            mailbox.display('登录邮箱    ' + self.session.masked)
            box.addWidget(mailbox)
            self.phone = label('', 'muted')
            self.bind_phone = button('绑定手机号', self.open_phone)
            self.rebind_phone = button('换绑手机号', self.open_phone)
            row(box, self.phone, None, self.bind_phone, self.rebind_phone)
            self.nickname = QLineEdit(self.session.nickname)
            self.nickname.setAccessibleName('昵称')
            self.nickname.setPlaceholderText('填写昵称，最多 20 个字')
            self.nickname.setMaxLength(20)
            box.addWidget(self.nickname)
            self.tip.setText('昵称将保存到放送部账号。')
            self.delete_request = button('申请注销', self.request_deletion, 'ghost')
        else:
            self.phone_available = page.service.phone_login_enabled is True and not register
            self.method = 'phone' if self.phone_available and page.store.last_method() == 'phone' else 'email'
            if not register:
                self.email_tab = button('邮箱登录', lambda: self.select_method('email'))
                self.phone_tab = button('手机号登录', lambda: self.select_method('phone'))
                self.methods = QButtonGroup(self)
                for tab in (self.email_tab, self.phone_tab):
                    self.methods.addButton(tab)
                    tab.setCheckable(True)
                    tab.setAutoDefault(False)
                if not self.phone_available:
                    self.phone_tab.setToolTip(PHONE_LOGIN_DISABLED)
                row(box, self.email_tab, self.phone_tab)
            box.addWidget(self.tip)
            self.email = QLineEdit()
            self.email.textChanged.connect(self.changed)
            self.send = button('', self.request_code)
            row(box, self.email, self.send)
            self.add_code(box)
        box.addWidget(self.remember)
        details = label('勾选后，Windows 将为当前用户加密保存登录凭据，下次联网验证。共用电脑请勿勾选。', 'hint')
        details.setWordWrap(True)
        box.addWidget(details)
        if self.session:
            box.addWidget(self.tip)
            pending = self.session.deletion_requested
            notice = f'{pending} 已记录申请，待人工核对' if pending else '仅提交申请，保留本机学习库'
            row(box, label(notice, 'muted'), None, self.delete_request)
        box.addWidget(self.message)
        self.submit = button(action, self.finish, 'go')
        row(box, None, button('取消', self.reject, 'ghost'), self.submit)
        if self.session:
            self.update_buttons()
        else:
            self.select_method(self.method)

    def select_method(self, method):
        if self.busy or (method == 'phone' and not self.phone_available):
            return
        if self.method != method:
            self.method = method
            self.email.clear()
            self.changed()
        sms = method == 'phone'
        if not self.register:
            (self.phone_tab if sms else self.email_tab).setChecked(True)
        self.email.setAccessibleName('手机号' if sms else '邮箱')
        self.email.setPlaceholderText('手机号 · 中国大陆 11 位' if sms else '输入邮箱地址')
        self.email.setMaxLength(40 if sms else 254)
        if sms:
            tip = MAINLAND_NOTICE + '已绑定的号码可直接登录，不会自动注册。未绑定请先用邮箱登录。'
        elif self.register:
            tip = '邮箱和验证码提交给上方 Supabase 服务。已有账号验证后进入原账号。首次登录可选择复制访客资料。'
        else:
            tip = '邮箱和验证码提交给上方 Supabase 服务。首次使用请先注册，可选择复制访客资料。'
            if not self.phone_available:
                tip += '手机号登录尚未启用。'
        self.tip.setText(tip)
        self.update_buttons()
        self.email.setFocus()

    def update_buttons(self):
        self.remember.setEnabled(not self.busy)
        if self.session:
            offered = self.page.service.phone_binding_enabled is True
            self.phone.setText('手机号    ' + (self.session.phone_status or
                                             ('未绑定' if offered else '短信验证待接入')))
            self.bind_phone.setVisible(not self.session.phone_status)
            self.bind_phone.setEnabled(not self.busy)
            self.rebind_phone.setVisible(self.session.phone_verified)
            self.rebind_phone.setEnabled(not self.busy)
            self.delete_request.setEnabled(not self.busy and not self.session.deletion_requested)
            self.nickname.setEnabled(not self.busy)
            self.submit.setEnabled(not self.busy)
            return
        if not self.register:
            self.email_tab.setEnabled(not self.busy)
            self.phone_tab.setEnabled(not self.busy and self.phone_available)
        self.email.setEnabled(not self.busy)
        self.update_code(self.method == 'phone')

    def request_code(self):
        if not self.current() or not self.send.isEnabled():
            return
        sms = self.method == 'phone'
        target = self.email.text().strip()
        if sms:
            target = self.check_phone(target)
            if not target:
                return
            revision = self.revision
            if (not confirm_sms(self, target, '登录') or revision != self.revision
                    or not self.current()):
                return
            task = partial(self.page.service.send_phone_login, target)
        else:
            if not valid_email(target):
                self.message.setText('请先填写有效的邮箱地址。')
                return
            task = partial(self.page.service.send_code, target, self.register)
        self.sent_to = ''
        self.set_cooldown(sms)
        self.start(task, timeout=45 if sms else 20)

    def finish(self):
        if self.busy or not self.current():
            return
        if self.session:
            name = self.nickname.text().strip()
            if name == self.session.nickname:
                self.receive(self.session)
            else:
                self.start(partial(self.page.service.rename, self.session, name))
        elif self.sent_to:
            if self.method == 'phone':
                self.start(partial(self.page.service.verify_phone_login, self.sent_to, self.code.text()),
                           timeout=35)
            else:
                self.start(partial(self.page.service.verify, self.sent_to, self.code.text()))

    def open_phone(self):
        if self.session.phone_verified:
            if self.page.service.phone_rebind_enabled is not True:
                QMessageBox.information(self, '换绑手机号', REBIND_DISABLED)
                return
        elif self.page.service.phone_binding_enabled is not True:
            QMessageBox.information(self, '绑定手机号', PHONE_DISABLED)
            return
        elif self.session.phone_status:
            return
        PhoneDialog(self).open()

    def request_deletion(self):
        if QMessageBox.question(self, '申请注销放送部账号',
                '将申请时间记录到当前账号，等待运营方人工核对。此操作不会通知管理员，也不会自动删除账号。'
                '请另行联系发布者确认处理进度。\n\n账号注销后可能无法登录这个学习库。'
                '本机资料会保留，建议先备份学习数据并另存原片。\n\n现在记录注销申请吗？',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes and self.isVisible():
            self.start(partial(self.page.service.request_deletion, self.session))

    def receive(self, result):
        if isinstance(result, AccountError):
            self.message.setText(str(result))
        elif result is None:
            if self.method == 'phone':
                self.sent_to = normalize_phone(self.email.text())
                self.message.setText('若尾号 ' + self.sent_to[-4:] + ' 已绑定且可接收短信，请填写验证码。'
                                     '未收到可改用邮箱登录。')
            else:
                self.sent_to = self.email.text().strip()
                self.message.setText('请查看收件箱或垃圾邮件，并在这里填写验证码。')
        else:
            remember = self.remember.isChecked()
            self.accept()
            if not self.session:
                self.page.open_library(result, remember, method=self.method)
            elif result.deletion_requested and not self.session.deletion_requested:
                self.page.set_session(result, '注销申请已记录，待人工核对。', self.page.remembered)
            else:
                self.page.persist(result, remember, '账号设置已保存。')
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


class SectionButton(QPushButton):
    """One accessible, full-width toggle with a trailing disclosure arrow."""
    entering = Signal()

    def __init__(self, title, glyph):
        super().__init__(title)
        self.setObjectName('accountSection')
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(True)
        self.setMinimumHeight(68)
        self.setIconSize(QSize(22, 22))
        self.setIcon(icon(glyph, IRIS))
        self.setProperty('glyph', glyph)
        self.setAccessibleName(title)
        self.setAccessibleDescription('展开' + title)
        self.toggled.connect(lambda on: self.setAccessibleDescription(('收起' if on else '展开') + title))

    def insert_panel(self, layout, panel):
        layout.addWidget(panel)
        # Lazily created panels otherwise come after the footer in the tab chain.
        # Include inactive theme tiles since their tab policy changes on selection.
        previous = self
        for child in panel.findChildren(QWidget):
            if child.focusPolicy() != Qt.NoFocus and child.window() is self.window():
                QWidget.setTabOrder(previous, child)
                previous = child

    def focusNextPrevChild(self, forward):
        moved = super().focusNextPrevChild(forward)
        if forward and moved and self.isChecked():
            self.entering.emit()
        return moved

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not event.isAutoRepeat():
                self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(self.palette().buttonText().color(), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.translate(self.width() - 34, self.height() // 2)
        if self.isChecked():
            painter.rotate(180)
        painter.drawPolyline([QPointF(-6, -3), QPointF(0, 3), QPointF(6, -3)])
        painter.end()


class AccountPage(AccountFlow, QWidget):
    def __init__(self, host, program_home):
        super().__init__()
        self.host = host
        self.program_home = program_home
        self.init_login(host.guest_home)
        self.offline = '服务待接入，可继续离线学习'
        try:
            self.service = AuthService.load(program_home)
        except AccountError as error:
            self.service = None
            self.offline = str(error)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        self.downloads = None
        self.overview = QScrollArea()
        self._anchor = None
        self.overview.verticalScrollBar().rangeChanged.connect(self._resize_sections)
        layout.addWidget(self.overview)
        self.overview.setWidgetResizable(True)
        view = QWidget()
        self.overview.setWidget(view)
        layout = QVBoxLayout(view)
        layout.setContentsMargins(16, 10, 16, 12)
        layout.setSpacing(16)
        banner = Landscape(wide=True)
        banner.setMinimumHeight(170)
        headline = QHBoxLayout(banner)
        headline.setContentsMargins(30, 18, 30, 18)
        headline.setSpacing(24)
        self.avatar = label('')
        self.avatar.setFixedSize(90, 90)
        headline.addWidget(self.avatar)
        top = QVBoxLayout()
        headline.addLayout(top, 1)
        self.profile = label('', 'heroLabel')
        self.profile.setTextInteractionFlags(Qt.TextSelectableByMouse)
        top.addWidget(self.profile)
        self.title = ProfileLabel('heroTitle')
        top.addWidget(self.title)
        self.settings = button('账号设置', self.settings_dialog, 'hero', 'person')
        self.identity = ProfileLabel('white')
        self.avatar_button = button('更换头像', self.change_avatar, 'hero')
        row(top, self.settings, self.avatar_button, self.identity, gap=12).setStretch(2, 1)
        layout.addWidget(banner)
        achievements, stats = panel(16)
        line = row(stats, label('学习成就', 'title'), gap=22)
        self.achievements = []
        for caption in ('有效学习时长', '学习天数', '已掌握单词'):
            column = QVBoxLayout()
            column.setSpacing(3)
            value = label('', 'head')
            column.addWidget(label(caption, 'muted'), 0, Qt.AlignCenter)
            column.addWidget(value, 0, Qt.AlignCenter)
            line.addLayout(column, 1)
            self.achievements.append(value)
        layout.addWidget(achievements)

        columns = QHBoxLayout()
        columns.setSpacing(16)
        layout.addLayout(columns)
        account = group(columns, '账号与服务', 'person')
        self.login = button('登录', lambda: self.open_form(False), 'go')
        self.register = button('注册', lambda: self.open_form(True))
        self.logout = button('退出登录', self.sign_out)
        self.switch_account = button('切换账号', lambda: self.open_form(False, switching=True))
        self.state = setting(account, '放送部账号', '', self.login, self.register,
                             self.switch_account, self.logout)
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

        self.backup_panel = None
        self.storage_panel = None
        self.appearance_btn, self.appearance_box = self._section(layout, '外观', 'picture', self.toggle_appearance)
        self.downloads_btn, self.downloads_box = self._section(layout, '我的资源', 'download', self.toggle_downloads)
        self.backup_btn, self.backup_box = self._section(layout, '备份与恢复', 'archive', self.toggle_backup)
        self.storage_btn, self.storage_box = self._section(layout, '存储管理', 'shelf', self.toggle_storage)
        self.update_btn, self.update_box = self._section(layout, '软件更新', 'settings', self.toggle_update)
        self.update_panel = UpdatePanel(self)
        self.update_btn.insert_panel(self.update_box, self.update_panel)
        self.update_panel.hide()
        layout.addStretch()
        self.refresh()

    def _section(self, layout, title, glyph, toggle):
        header = SectionButton(title, glyph)
        section = QVBoxLayout()
        section.setSpacing(10)
        section.addWidget(header)
        layout.addLayout(section)
        header.entering.connect(partial(self._reveal, header, section))
        header.clicked.connect(toggle)
        return header, section

    def _available(self):
        return not self.host.retired and not self.frozen and self.host.current_page() == 'account'

    def _resize_sections(self, minimum, maximum):
        # A late media scan may add or remove the grid above the opened section.
        # Respect scrolling since it was opened, including scrolls to another card.
        if self._anchor:
            header, section, previous = self._anchor
            self._anchor = None
            if (header.isChecked() and self._available()
                    and self.overview.verticalScrollBar().value() in (previous, min(previous, maximum))):
                self._reveal(header, section)

    def _reveal(self, header, section):
        self._anchor = None
        # Wait for the outer scroll area to recompute its range. If the panel
        # is taller than the viewport, keep the toggle and first controls in view.
        def reveal():
            if not header.isChecked() or not self._available():
                return
            scroll = self.overview
            bar = scroll.verticalScrollBar()
            rect = section.geometry()
            bottom = rect.bottom() + 12 - scroll.viewport().height()
            bar.setValue(min(rect.top() - 8, max(bar.value(), bottom)))
            self._anchor = header, section, bar.value()
        QTimer.singleShot(0, self, reveal)

    def toggle_appearance(self, opened):
        controller = self.host.appearance
        if self._available():
            if opened:
                controller.open()
            elif controller.dialog is not None:
                controller.dialog.reject()
        self.appearance_btn.setChecked(controller.dialog is not None)

    def show_appearance(self, page):
        self.appearance_btn.insert_panel(self.appearance_box, page)
        self.appearance_btn.setChecked(True)
        page.show()
        self._reveal(self.appearance_btn, self.appearance_box)

    def leave_appearance(self, page):
        self.appearance_btn.setChecked(False)
        page.hide()
        self.appearance_box.removeWidget(page)
        if self._available():
            self.appearance_btn.setFocus(Qt.OtherFocusReason)
            self.overview.ensureWidgetVisible(self.appearance_btn)

    def toggle_downloads(self, opened):
        if self._available():
            if opened:
                self.show_downloads()
            elif self.downloads is not None:
                self.downloads.hide()
        self.downloads_btn.setChecked(self.downloads is not None and not self.downloads.isHidden())

    def show_downloads(self):
        if not self._available():
            return
        if self.downloads is None:
            from downloads455 import Downloads
            self.downloads = Downloads(self.host)
            self.downloads_btn.insert_panel(self.downloads_box, self.downloads)
        self.downloads_btn.setChecked(True)
        self.downloads.show()
        self._reveal(self.downloads_btn, self.downloads_box)

    def toggle_backup(self, opened):
        if self._available():
            if opened:
                if self.backup_panel is None:
                    from backup_ui460 import BackupPanel
                    self.backup_panel = BackupPanel(self.host)
                    self.backup_btn.insert_panel(self.backup_box, self.backup_panel)
                self.backup_panel.refresh()
                self.backup_panel.show()
                self._reveal(self.backup_btn, self.backup_box)
            elif self.backup_panel is not None:
                self.backup_panel.hide()
        self.backup_btn.setChecked(self.backup_panel is not None and not self.backup_panel.isHidden())

    def toggle_storage(self, opened):
        if self._available():
            if opened:
                if self.storage_panel is None:
                    from storage_ui462 import StoragePanel
                    self.storage_panel = StoragePanel(self.host)
                    self.storage_btn.insert_panel(self.storage_box, self.storage_panel)
                self.storage_panel.show()
                self.storage_panel.scan()
                self._reveal(self.storage_btn, self.storage_box)
            elif self.storage_panel is not None:
                self.storage_panel.collapse()
        self.storage_btn.setChecked(self.storage_panel is not None and not self.storage_panel.isHidden())

    def toggle_update(self, opened):
        if self._available():
            if opened:
                self.update_panel.load()
                self.update_panel.show()
                self._reveal(self.update_btn, self.update_box)
            else:
                self.update_panel.hide()
        self.update_btn.setChecked(not self.update_panel.isHidden())

    def show_overview(self):
        draft = self.host.appearance.dialog
        if draft is not None:
            draft.reject()
        if self.downloads is not None:
            self.downloads.hide()
        self.downloads_btn.setChecked(False)
        if self.backup_panel is not None:
            self.backup_panel.hide()
        self.backup_btn.setChecked(False)
        if self.storage_panel is not None:
            self.storage_panel.collapse()
        self.storage_btn.setChecked(False)
        self.update_panel.hide()
        self.update_btn.setChecked(False)
        self.overview.verticalScrollBar().setValue(0)

    def shutdown(self):
        self.update_panel.shutdown()
        if self.storage_panel is not None:
            self.storage_panel.collapse()
        if self.downloads is not None:
            self.downloads.shutdown()
        super().shutdown()

    def refresh(self):
        session = self.session
        logged = session is not None
        self.profile.setText(f'UID   {session.uid}     ·     注册于 {session.registered or "未知"}'
                             if logged else '我的    /    絵星☆放送部')
        self.avatar.setPixmap(portrait(self.host.study_home / AVATAR if logged else None))
        self.avatar_button.setVisible(logged)
        self.title.display((session.nickname or '放送部成员') if logged else '本机访客')
        self.identity.display(session.masked if logged else '无需登录即可学习，进度保存在这台电脑上')
        state = '已记住登录' if self.remembered else '仅本次登录'
        if logged and session.deletion_requested:
            state = '注销申请已记录，待人工核对'
        self.state.setText(('正在续期…' if self.refreshing else state) if logged else
                           '手机号或邮箱登录 · 邮箱注册' if self.service and self.service.phone_login_enabled is True
                           else '使用邮箱验证码登录或注册' if self.service else self.offline)
        enabled = not (self.signing_out or self.refreshing or self.expiring)
        self.settings.setEnabled(enabled)
        for control in (self.switch_account, self.logout):
            control.setVisible(logged)
            control.setEnabled(enabled)
        for control in (self.login, self.register):
            control.setVisible(not logged)
            control.setEnabled(bool(self.service) and enabled)
            control.setToolTip('' if self.service else self.offline)
        try:
            days, _, _ = self.host.today.activity.summary(date.today())
            info = cards(self.host.db_path, time.time())
            active = len(set(days) | info['dates'])
            totals = duration(sum(days.values())), f'{active} 天', f"{info['mastered']} 词"
        except (OSError, sqlite3.Error, TypeError, ValueError, OverflowError):
            totals = ('暂不可用',) * 3
        for item, total in zip(self.achievements, totals):
            item.setText(total)

    def change_avatar(self):
        if not self.session:
            return
        path = QFileDialog.getOpenFileName(self, '选择本机头像', '', '图片 (*.png *.jpg *.jpeg *.webp *.bmp)')[0]
        if not path or not self.session:
            return
        try:
            dialog = AvatarDialog(self, read_image(path))
            if dialog.exec() == QDialog.Accepted and self.session:
                dialog.crop.save(self.host.study_home / AVATAR)
                self.refresh()
                self.host.status.setText('已更新本机头像，未上传图片。')
            dialog.deleteLater()
        except (ValueError, OSError):
            QMessageBox.warning(self, '未更新头像', '请检查图片格式、目录权限，并选择 3200 万像素以内的图片。')

    def open_form(self, register, switching=False):
        if self.service and not self.signing_out and not self.refreshing:
            AccountDialog(self, register, switching).open()

    def settings_dialog(self):
        if self.service:
            self.open_form(False)
        else:
            QMessageBox.information(self, '账号设置', self.offline +
                '\n\n当前版本尚未连接放送部账号服务。由发布者配置 Supabase 后，'
                '可以用邮箱验证码注册、登录和修改昵称。\n\n本机学习、备份和 B 站登录均可独立使用。')

    def privacy(self):
        QMessageBox.information(self, '隐私说明',
            '邮箱、验证码、昵称及主动提交的注销申请时间由发布者配置的 Supabase 服务处理。'
            '手机号登录、绑定或换绑时，号码会提交给该项目，确认发送短信后还会交给短信服务商。'
            '本机记录上次成功登录的方式，不记住邮箱地址或手机号。'
            '选择记住登录时，仅用当前 Windows 用户的系统保护机制加密保存续期所需凭据。'
            '重启会联网验证。退出或登录失效后需重新验证。\n\n'
            '课程、笔记、头像、收藏和学习统计仅保存在本机。访客库和账号库分开，退出不会删除资料。'
            '学习库文件没有加密。共用电脑请使用不同 Windows 用户，并分别选择私有的安装目录和学习资料目录。\n\n'
            'B 站登录和 AI 服务设置独立，切换放送部账号后仍可使用。发送给讲解服务的内容另行确认。\n\n'
            '软件更新默认不联网。手动检查或开启自动检查后会访问 GitHub，下载时还会连接其文件服务。'
            '更新请求不含学习资料、账号或密钥。本安装的更新设置和下载包由各学习库共用。')
