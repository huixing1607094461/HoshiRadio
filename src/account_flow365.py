"""Asynchronous login and atomic handoff between local study windows."""
from functools import partial
from queue import Empty, Queue
from threading import Thread
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from auth365 import AccountError, EXPIRED, Expired
from archive35 import PendingError
from profiles365 import LoginStore, has_guest_data, import_guest, library


def _worker(task, channel):
    try:
        channel.put(task())
    except AccountError as exc:
        channel.put(type(exc)(str(exc)))
    except Exception:
        channel.put(AccountError('操作未完成，请检查网络、磁盘空间或目录权限。'))


def run_request(parent, task, done, *, timeout=20):
    """Only the UI timer consumes results. Destroying its owner discards late replies."""
    channel = Queue()
    timer = QTimer(parent)
    deadline = time.monotonic() + timeout if timeout else None

    def poll():
        if deadline is not None and time.monotonic() >= deadline:
            result = AccountError('请求超时，请稍后再试。')
        else:
            try:
                result = channel.get_nowait()
            except Empty:
                return
        timer.stop()
        timer.deleteLater()
        done(result)

    timer.timeout.connect(poll)
    timer.start(80)
    Thread(target=_worker, args=(task, channel), daemon=True).start()


class AccountFlow:
    def init_login(self, home):
        self.home = home
        self.store = LoginStore(home)
        self.session = None
        self.resend_at = self.phone_resend_at = 0
        self.signing_out = self.remembered = self.closed = False
        self.frozen = False
        self.restoring = self.resume_bili = self.refreshing = self.expiring = False
        self.expiry = QTimer(self)
        self.expiry.timeout.connect(self.expire)

    def restore_login(self):
        if not self.service or not self.store.path.exists():
            return
        try:
            credentials = self.store.load(self.service.host)
        except AccountError as error:
            self.host.status.setText(self.forget_login(str(error)))
            return
        if credentials:
            self.restoring = True
            self.freeze(True, '正在验证已记住的登录…')
            run_request(self, partial(self.service.refresh, *credentials), self.restored)

    def freeze(self, busy, message=''):
        self.frozen = busy
        self.host.pages.setVisible(not busy)
        self.host.pages.setEnabled(not busy)
        if busy and self.host.task_dialog:
            self.host.task_dialog.hide()
        self.host.pending.setVisible(not busy)
        self.host.nav_frame.setEnabled(not busy)
        self.host.footer.setEnabled(not busy)
        self.host.setAcceptDrops(not busy)
        self.host.status.setText(message)

    def restored(self, result):
        if self.closed:
            return
        self.restoring = False
        if isinstance(result, AccountError):
            self.freeze(False, self.forget_login(str(result) + ' 已回到访客，请重新登录。'))
            if self.resume_bili:
                self.host.restore_account()
            return
        self.open_library(result, True, restored=True)

    def set_session(self, session, message, remembered=False):
        if self.closed:
            return
        self.expiry.stop()
        self.session, self.remembered = session, remembered
        if session:
            remaining = session.expires - time.time()
            self.renew_at = session.expires - min(60, max(0, remaining / 5))
            self.expiry.start(1000)
            if remaining <= 0:
                self.force_guest()
                return
        self.refresh()
        self.host.status.setText(message)

    def forget_login(self, message):
        try:
            self.store.forget()
        except AccountError as error:
            return message + ' ' + str(error)
        return message

    def persist(self, session, remember, message):
        try:
            if remember:
                self.store.save(self.service.host, session)
            else:
                self.store.forget()
        except AccountError as error:
            remember = False
            message = self.forget_login(str(error))
        self.set_session(session, message, remember)

    def phone_session_closed(self, current, result):
        if not self.closed and self.session is current and result:
            self.host.status.setText('未能确认服务端已结束验证前的登录。')

    def record_method(self, session, method):
        if (method and self.session is session and not self.closed and not self.expiring
                and not self.store.save_method(method)):
            self.host.status.setText(self.host.status.text() + ' 未能保存登录方式。')

    def expire(self):
        if self.closed or self.host.archiving:
            return
        if self.expiring:
            self.finish_expiry()
            return
        session = self.session
        if not session:
            return
        now = time.time()
        if now >= session.expires:
            self.force_guest()
        elif (session.refresh_token and now >= self.renew_at and not self.refreshing
              and not QApplication.activeModalWidget()):
            self.refreshing = True
            self.refresh()
            run_request(self, partial(self.service.refresh, session.uid, session.refresh_token),
                        partial(self.renewed, session))

    def renewed(self, previous, result):
        if self.closed or self.session is not previous:
            return
        self.refreshing = False
        if isinstance(result, Expired) or previous.expires <= time.time():
            self.force_guest()
        elif isinstance(result, AccountError):
            self.renew_at = time.time() + 15
            self.refresh()
            self.host.status.setText('暂时无法续期。登录到期后将返回访客。')
        else:
            self.persist(result, self.remembered, self.host.status.text())

    def force_guest(self):
        if self.closed or self.expiring:
            return
        self.session = None
        self.expiring = True
        self.expiry.start(500)
        self.expiry_message = self.forget_login(EXPIRED)
        w = self.host
        w.queue_timer.stop()
        w.cancel_notes()
        if w.playback_full:
            w.toggle_fullscreen()
        for dialog in w.findChildren(QDialog):
            if dialog.isVisible():
                dialog.reject()
        w.silence()
        w.collection.leave()
        w.shelf.stopped_search()
        w.desk.cancel()
        if w.reader.job:
            w.reader.job.set()
        if w.downloading:
            w.stop.keep = True
        if w.analyzing or w.downloading or w.logging_in:
            w.stop.set()
        self.freeze(True, self.expiry_message + ' 正在保存本机进度…')
        self.finish_expiry()

    def idle(self):
        w = self.host
        return not (w.close_after or w.archiving or w.processing or w.analyzing or w.downloading
                    or w.logging_in or w.checking_account or w.shelf.fetching
                    or w.reader.job or w.tasks.unfinished_tasks or not w.events.empty())

    def finish_expiry(self):
        if self.idle() and not QApplication.activeModalWidget():
            if (self.host.checkpoint() is False or getattr(self.host, 'book_dirty', False)
                    or not self.host.today.save()):
                self.host.status.setText('登录已过期。保存失败，请检查磁盘空间与目录权限。')
                return
            self.rebuild(None, False, self.expiry_message)

    def ready(self):
        w = self.host
        if (not self.idle() or not w.start.isEnabled() or self.refreshing or self.expiring
                or self.signing_out or self.restoring or any(j.state == '等待' for j in w.transfers)):
            w.status.setText('请等待当前任务完成，或先在「任务」中暂停队列，再切换账号。')
            return False
        if w.checkpoint() is False or not w.allow_switch() or getattr(w, 'book_dirty', False):
            return False
        if w.playlist_dialog is not None:
            w.playlist_dialog.stop()
        w.today.activity.tick(leave=True)
        return w.today.save()

    def choose_import(self, session):
        box = QMessageBox(self)
        box.setWindowTitle('首次使用此账号的本机学习库')
        box.setTextFormat(Qt.PlainText)
        box.setText(f'要将访客资料复制到 {session.masked} 的空学习库吗？')
        box.setInformativeText(
            '先在「学习备份」创建访客学习 ZIP，再复制课程、词库、笔记、收藏、统计和下载视频。'
            'ZIP 不含视频。外部原片仍引用原文件。\n\n'
            '访客原库保持可用。目标已有资料时停止导入，不合并或覆盖。'
            '选择从空库开始后不再提示，可自行导出访客备份。')
        copy = box.addButton('备份并复制', QMessageBox.AcceptRole)
        empty = box.addButton('从空库开始', QMessageBox.ActionRole)
        cancel = box.addButton('取消登录', QMessageBox.RejectRole)
        box.setDefaultButton(empty)
        box.setEscapeButton(cancel)
        box.exec()
        return True if box.clickedButton() == copy else False if box.clickedButton() == empty else None

    def open_library(self, session, remember, *, restored=False, method=None):
        if self.closed:
            return
        if session.expires <= time.time():
            self.failed_switch(EXPIRED)
            return
        if not restored and not self.ready():
            return
        try:
            target = library(self.home, self.service.host, session.uid)
            if self.session and session.uid == self.session.uid:
                self.persist(session, remember, '已重新验证当前账号。')
                self.record_method(session, method)
                return
            if not target.exists() and not restored and has_guest_data(self.home):
                choice = self.choose_import(session)
                if choice is None or self.closed or self.expiring:
                    return
                if choice:
                    self.host.archiving = True
                    self.freeze(True, '正在备份并复制访客学习资料和下载视频，请稍候…')
                    run_request(self, partial(import_guest, self.home, self.service.host, session.uid),
                                partial(self.imported, session, remember, method=method), timeout=None)
                    return
            target.mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError, AccountError):
            self.failed_switch('无法打开此账号的学习库，原有资料未改动。请检查目录权限。')
            return
        message = '已恢复登录' if restored else '已登录，此账号使用独立的本机学习库'
        self.rebuild(session, remember, message, restored=restored, method=method)

    def imported(self, session, remember, result, *, method=None):
        self.host.archiving = False
        if isinstance(result, AccountError):
            self.failed_switch('导入失败，仍使用原学习库。')
            if self.expiring:
                return
            QMessageBox.warning(self, '未能导入访客资料',
                                str(result) + '\n原库保留。请核对学习资料及磁盘空间后重试。')
            return
        self.rebuild(session, remember, '已导入访客资料，原库和「学习备份」中的访客快照已保留。',
                     method=method)

    def failed_switch(self, message):
        if self.session and self.session.expires <= time.time():
            self.force_guest()
            return
        self.freeze(False, message)
        if self.resume_bili:
            self.resume_bili = False
            self.host.restore_account()

    def rebuild(self, session, remember, message, *, restored=False, method=None):
        """A window owns its queues, database paths, players and completion callbacks."""
        old = self.host
        previous = self.session
        if session and session.expires <= time.time():
            self.failed_switch(EXPIRED)
            return
        try:
            target = library(self.home, self.service.host, session.uid) if session else self.home
            old.teaching.flush()
            fresh = type(old)(target, startup=False, guest_home=self.home)
        except PendingError:
            notice = '目标学习库有未完成的恢复，无法安全回退。请保留该库和恢复前快照，关闭占用程序后重试。'
            if self.expiring:
                old.status.setText(notice)
            else:
                self.failed_switch(notice)
            return
        except Exception:
            if self.expiring:
                old.status.setText('暂时无法打开访客库，请检查学习目录或重启。')
            else:
                self.failed_switch('无法打开新学习库，已保留原窗口和资料。')
            return
        if session and session.expires <= time.time():
            fresh.close()
            fresh.deleteLater()
            self.failed_switch(EXPIRED)
            return
        if old.playlist_dialog is not None:
            old.playlist_dialog.reset()
        page = fresh.account_page
        page.service = self.service
        page.resend_at = self.resend_at
        page.phone_resend_at = self.phone_resend_at
        fresh.setAttribute(Qt.WA_DontShowOnScreen, old.testAttribute(Qt.WA_DontShowOnScreen))
        fresh.restoreGeometry(old.saveGeometry())
        # Holders of both temporary and persistent Edge profiles must survive a handoff.
        fresh.session, old.session = old.session, None
        fresh.profile_lock, old.profile_lock = old.profile_lock, None
        fresh.account_state = old.account_state
        fresh.login_btn.setText(old.login_btn.text())
        fresh.remember.setChecked(old.remember.isChecked())
        fresh.account_controls()
        if old.teaching.dirty:
            fresh.teaching.active = old.teaching.active
            fresh.teaching.profiles = list(old.teaching.profiles)
            fresh.teaching.restore()
            fresh.teaching.dirty = True
        if not restored:
            fresh.switch('account')
        if fresh.reverted_restore:
            message += '。上次恢复中断，已回退到恢复前的资料。'
        if session:
            page.persist(session, remember, message)
        else:
            page.set_session(None, message)
        QApplication.instance().station_window = fresh
        fresh.show()
        old.close()
        old.deleteLater()
        if session and not restored:
            page.record_method(session, method)
        if self.resume_bili:
            fresh.restore_account()
        if previous and (not session or (previous.uid != session.uid and session.token != previous.token)):
            page.signing_out = True
            page.refresh()
            run_request(page, partial(self.service.logout, previous), page.signed_out)

    def sign_out(self):
        if not self.session or not self.ready():
            return
        try:
            self.store.forget()
        except AccountError as error:
            self.host.status.setText(str(error))
            return
        self.rebuild(None, False, '本机已退出，正在结束本次登录…')

    def signed_out(self, result):
        if self.closed:
            return
        self.signing_out = False
        self.refresh()
        if result:
            self.host.status.setText('本机已退出原账号，未能确认服务端退出。')
        elif not self.session:
            self.host.status.setText('已退出放送部账号，账号学习资料仍保存在本机。')

    def shutdown(self):
        self.closed = True
        self.expiry.stop()
        self.session = None
        for dialog in self.findChildren(QDialog):
            dialog.reject()
