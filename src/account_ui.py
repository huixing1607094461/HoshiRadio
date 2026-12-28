"""Station account settings and local study profile."""
from datetime import date
from functools import partial
from html import escape
import sqlite3
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QLabel, QLineEdit, QMessageBox, QScrollArea,
                               QSizePolicy, QVBoxLayout, QHBoxLayout, QWidget)

from account_flow365 import AccountFlow, run_request
from auth365 import (AccountError, AuthService, Expired, PHONE_DISABLED, PHONE_FORMAT,
                     valid_email, valid_phone)
from avatar365 import AvatarDialog, portrait, read_image
from design import Check, button, label, panel, row
from profiles365 import AVATAR
from today import cards
from today_ui import duration
from twilight import Landscape, icon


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


class PhoneDialog(QDialog):
    def __init__(self, settings):
        super().__init__(settings)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.settings = settings
        self.page = settings.page
        self.session = settings.session
        self.sent_to = ''
        self.busy = False
        self.setWindowTitle('绑定手机号')
        self.setFixedWidth(460)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 22)
        box.setSpacing(12)
        box.addWidget(label('首次绑定手机号', 'title'))
        box.addWidget(label(self.page.service.host, 'muted'))
        self.number = QLineEdit()
        self.number.setPlaceholderText('+ 国家或地区码和手机号')
        self.number.setAccessibleName('带国家或地区码的手机号')
        self.number.setMaxLength(32)
        self.send = button('发送短信', self.send_code)
        row(box, self.number, self.send)
        self.code = QLineEdit()
        self.code.setPlaceholderText('短信中的数字验证码')
        self.code.setAccessibleName('短信验证码')
        self.code.setMaxLength(10)
        self.code.setEchoMode(QLineEdit.Password)
        box.addWidget(self.code)
        self.number.textChanged.connect(self.changed)
        hint = label('例如中国大陆号码以 +86 开头，日本号码以 +81 开头。'
                     '仅支持首次绑定，绑定后仍使用邮箱登录。', 'muted')
        hint.setWordWrap(True)
        box.addWidget(hint)
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        box.addWidget(self.message)
        self.submit = button('验证并绑定', self.verify, 'go')
        row(box, None, button('取消', self.reject, 'ghost'), self.submit)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.update_buttons)
        self.clock.start(500)
        self.update_buttons()

    def changed(self):
        self.sent_to = ''
        self.code.clear()
        self.message.clear()
        self.update_buttons()

    def update_buttons(self):
        seconds = max(0, int(self.page.phone_resend_at - time.monotonic() + .99))
        self.send.setText(f'{seconds} 秒后重发' if seconds else '重新发送' if self.sent_to else '发送短信')
        self.send.setEnabled(not self.busy and not seconds)
        self.number.setEnabled(not self.busy)
        self.code.setEnabled(not self.busy and bool(self.sent_to))
        self.submit.setEnabled(self.code.isEnabled())

    def send_code(self):
        number = self.number.text().strip()
        if not valid_phone(number):
            self.message.setText(PHONE_FORMAT)
            return
        if (QMessageBox.question(self, '确认发送短信',
                f'向尾号 {number[-4:]} 的手机号发送绑定验证码？\n\n'
                '号码将提交给上方 Supabase 项目和短信服务商，发送可能产生费用。'
                '关闭窗口无法撤回已提交的请求。',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes
                or not self.isVisible() or self.page.session is not self.session):
            return
        self.page.phone_resend_at = time.monotonic() + 60
        self.sent_to = ''
        self.start(partial(self.page.service.send_phone_code, self.session, number))

    def verify(self):
        if self.sent_to:
            self.start(partial(self.page.service.verify_phone, self.session, self.sent_to, self.code.text()))

    def start(self, task):
        self.busy = True
        self.code.clear()
        self.message.setText('正在连接短信验证服务…')
        self.update_buttons()
        run_request(self, task, self.receive, timeout=45)

    def receive(self, result):
        if not self.isVisible() or self.page.closed or self.page.session is not self.session:
            return
        self.busy = False
        if isinstance(result, Expired):
            self.reject()
            self.page.force_guest()
            return
        if isinstance(result, AccountError):
            self.message.setText(str(result))
        elif result is None:
            self.sent_to = self.number.text().strip()
            self.message.setText('请填写尾号 ' + self.sent_to[-4:] + ' 收到的验证码。')
        else:
            self.page.persist(result, self.page.remembered, '手机号已验证并绑定。')
            self.settings.session = result
            self.settings.update_buttons()
            self.settings.message.setText('已绑定手机号，仍可使用邮箱登录。')
            if result.token != self.session.token:
                run_request(self.page, partial(self.page.service.logout, self.session),
                            partial(self.page.phone_session_closed, result))
            self.accept()
            return
        self.update_buttons()
        if self.sent_to:
            self.code.setFocus()


class AccountDialog(QDialog):
    def __init__(self, page, register=False, switching=False):
        super().__init__(page)
        self.page = page
        self.register = register
        self.session = None if switching else page.session
        self.busy = False
        self.sent_to = ''
        self.setAttribute(Qt.WA_DeleteOnClose)
        action = '保存设置' if self.session else '注册并登录' if register else '登录'
        self.setWindowTitle('账号设置' if self.session else '切换账号' if switching else action + '放送部')
        self.setFixedWidth(450)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 24, 24, 22)
        box.setSpacing(12)
        box.addWidget(label(self.windowTitle(), 'title'))
        box.addWidget(label(page.service.host, 'muted'))
        self.remember = Check('在此电脑记住登录')
        self.remember.setChecked(bool(self.session and page.remembered))
        if self.session:
            mailbox = ProfileLabel('')
            mailbox.display('登录邮箱    ' + self.session.masked)
            box.addWidget(mailbox)
            self.phone = label('', 'muted')
            self.bind_phone = button('绑定手机号', self.open_phone)
            row(box, self.phone, None, self.bind_phone)
            self.nickname = QLineEdit(self.session.nickname)
            self.nickname.setAccessibleName('昵称')
            self.nickname.setPlaceholderText('填写昵称，最多 20 个字')
            self.nickname.setMaxLength(20)
            box.addWidget(self.nickname)
            info = '昵称保存到放送部账号。'
            self.delete_request = button('申请注销', self.request_deletion, 'ghost')
            self.delete_request.setEnabled(not self.session.deletion_requested)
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
            info += '邮箱和验证码仅提交给上方 Supabase 服务。首次登录可选择复制访客资料。'
            self.clock = QTimer(self)
            self.clock.timeout.connect(self.update_buttons)
            self.clock.start(500)
        box.addWidget(self.remember)
        info += '记住登录会用当前 Windows 用户加密保存续期凭据，下次联网验证。共用电脑请勿勾选。'
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        tip = label(info, 'muted')
        tip.setWordWrap(True)
        box.addWidget(tip)
        if self.session:
            pending = self.session.deletion_requested
            notice = f'{pending} 已记录申请，待人工核对' if pending else '仅提交申请，保留本机学习库'
            row(box, label(notice, 'muted'), None, self.delete_request)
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
        self.remember.setEnabled(not self.busy)
        if self.session:
            offered = self.page.service.phone_binding_enabled is True
            self.phone.setText('手机号    ' + (self.session.phone_status or
                                             ('未绑定' if offered else '短信验证待接入')))
            self.bind_phone.setVisible(not self.session.phone_status)
            self.bind_phone.setEnabled(not self.busy)
            self.delete_request.setEnabled(not self.busy and not self.session.deletion_requested)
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
            name = self.nickname.text().strip()
            if name == self.session.nickname:
                self.receive(self.session)
            else:
                self.start(partial(self.page.service.rename, self.session, name))
        elif self.sent_to:
            self.start(partial(self.page.service.verify, self.sent_to, self.code.text()))
            self.code.clear()

    def open_phone(self):
        if self.page.service.phone_binding_enabled is not True:
            QMessageBox.information(self, '绑定手机号', PHONE_DISABLED)
        elif not self.session.phone_status:
            PhoneDialog(self).open()

    def request_deletion(self):
        if QMessageBox.question(self, '申请注销放送部账号',
                '将申请时间记录到当前账号，等待运营方人工核对。此操作不会通知管理员，也不会自动删除账号。'
                '请另行联系发布者确认处理进度。\n\n账号注销后可能无法登录这个学习库。'
                '本机资料会保留，建议先备份学习数据并另存原片。\n\n现在记录注销申请吗？',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes and self.isVisible():
            self.start(partial(self.page.service.request_deletion, self.session))

    def receive(self, result):
        if not self.isVisible() or self.page.closed or self.page.expiring:
            return
        self.busy = False
        if isinstance(result, Expired):
            self.reject()
            self.page.force_guest()
            return
        if isinstance(result, AccountError):
            self.message.setText(str(result))
        elif result is None:
            self.sent_to = self.email.text().strip()
            self.message.setText('请查看收件箱或垃圾邮件，并在这里填写验证码。')
        else:
            remember = self.remember.isChecked()
            self.accept()
            if not self.session:
                self.page.open_library(result, remember)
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


class AccountPage(AccountFlow, QScrollArea):
    def __init__(self, host, home):
        super().__init__()
        self.host = host
        self.init_login(home)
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

        data, box = panel(22)
        setting(box, '本机学习备份', '备份课程记录、笔记、收藏与词库。请另存原片，备份中不含账号凭据。',
                button('恢复备份', lambda: host.archive(True), 'ghost'),
                button('备份学习数据', lambda: host.archive(False), '', 'archive'))
        layout.addWidget(data)
        layout.addStretch()
        self.refresh()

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
                           '使用邮箱验证码登录或注册' if self.service else self.offline)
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
            '选择绑定手机号并确认发送后，号码还将交给该项目及其短信服务商。'
            '选择记住登录时，仅用当前 Windows 用户的系统保护机制加密保存续期所需凭据。'
            '重启会联网验证。退出或登录失效后需重新验证。\n\n'
            '课程、笔记、头像、收藏和学习统计仅保存在本机。访客库和账号库分开，退出不会删除资料。'
            '访客资料对本机使用者可见，学习库文件没有加密。共用电脑请使用不同 Windows 用户和安装目录。\n\n'
            'B 站登录和 AI 服务设置独立，切换放送部账号后仍可使用。发送给讲解服务的内容另行确认。')
