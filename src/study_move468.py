"""Quiesce one desktop, copy off the GUI thread, then reopen the selected library."""
from pathlib import Path
from queue import SimpleQueue
from threading import Thread
import time

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QProgressBar, QVBoxLayout

from profiles365 import library
from resource_ui import amount
from storage_paths import StudyLocationError, study_root


class Transfer(QDialog):
    """Keep the event loop responsive without letting Esc abandon a writer."""
    def __init__(self, hidden):
        super().__init__()
        self.setAttribute(Qt.WA_DontShowOnScreen, hidden)
        self.setWindowFlag(Qt.WindowCloseButtonHint, False)
        self.setWindowTitle('迁移学习资料')
        self.setMinimumWidth(430)
        layout = QVBoxLayout(self)
        self.stage = QLabel('正在检查学习资料和目标磁盘…')
        layout.addWidget(self.stage)
        bar = QProgressBar()
        bar.setRange(0, 0)
        layout.addWidget(bar)
        layout.addWidget(QLabel('核对完成后将自动重新打开。请保持磁盘连接。'))
        self.messages = SimpleQueue()
        self.error = None
        self.receipt = {}

    def reject(self):
        pass

    def run(self, program, source, target):
        import migrate_install

        def copy():
            try:
                migrate_install.relocate_study(program, source, target, progress=self.messages.put,
                                               receipt=self.receipt)
            except (migrate_install.Unsafe, StudyLocationError) as exc:
                self.error = str(exc)
            except ValueError:
                self.error = '无法核对学习资料或中断任务，请检查原库后重试。'
            except Exception:
                self.error = '请检查磁盘空间、写入权限和文件占用后重试。'

        self._wait(copy)

    def release(self, program, source, target):
        """The new window is already initialized. Never roll it back on cleanup errors."""
        self.stage.setText('正在复核新旧文件并清理已迁移的旧副本…')
        self.removed = (0, 0)

        def clean():
            try:
                from release_old469 import release_files
                self.removed = release_files(program, source, target, self.receipt)
            except Exception:
                # No retry from a stale receipt after a link, lock or disk change.
                return

        try:
            self._wait(clean)
        except RuntimeError:
            pass
        count, size = self.removed
        if count == sum(old is not None for old, _ in self.receipt.values()):
            return f'已清理原位置的 {count} 个文件（共 {amount(size)}），备份仍保留。'
        return '原位置未能全部清理。请核对文件占用、磁盘连接及目录权限。'

    def _wait(self, work):
        worker = Thread(target=work)
        timer = QTimer(self)

        def poll():
            while not self.messages.empty():
                self.stage.setText(self.messages.get())
            if not worker.is_alive():
                self.accept()

        timer.timeout.connect(poll)
        worker.start()
        timer.start(100)
        self.exec()
        timer.stop()
        worker.join()


def _idle(host):
    if (not host.backup_schedule._idle() or host.notes_in_flight()
            or host.account_page.update_panel.job is not None):
        raise RuntimeError('请暂停播放、关闭练习窗口，等待导入、讲解、下载、更新检查和备份结束后再试。')


def request_move(host, target):
    """No live player, database or queue is redirected to another library."""
    from storage_paths import check_relocation
    page = host.account_page
    program, source = page.program_home, host.guest_home
    _idle(host)
    check_relocation(program, source, Path(target))
    if not page.ready():
        raise RuntimeError('尚未完成保存。请核对学习进度后重试。')
    _idle(host)
    session = page.session
    if host.study_home != (library(source, page.service.host, session.uid) if session else source):
        raise RuntimeError('当前账号或学习库已变化，请重新打开软件后再试。')
    host.teaching.flush()
    if host.teaching.dirty:
        raise RuntimeError('讲解设置尚未保存。请检查目录权限并保存设置后重试。')

    app = QApplication.instance()
    previous = app.quitOnLastWindowClosed()
    hidden = host.testAttribute(Qt.WA_DontShowOnScreen)
    geometry = host.saveGeometry()
    dialog = Transfer(hidden)
    app.setQuitOnLastWindowClosed(False)
    try:
        # A temporary Edge session is owned by its window, outside the study library.
        browser, lock = host.session, host.profile_lock
        login_text = host.login_btn.text()
        host.session = host.profile_lock = None
        if not host.close():
            host.session, host.profile_lock = browser, lock
            raise RuntimeError('未能关闭当前学习库，迁移已取消。')
        try:
            try:
                dialog.run(program, source, target)
            except (ImportError, RuntimeError):
                dialog.error = '无法启动迁移，请检查安装完整性后重试。'
            root = study_root(program)
            if root not in (source, target):
                raise ValueError
            moved = root == target
            notice = ('学习资料已迁移。' if moved else
                      '未完成迁移，已重新打开原库。' + (dialog.error or '请检查目录后重试。'))
            if session and session.expires <= time.time():
                session = None
                notice += ' 登录已过期，请重新登录。'
            current = library(root, page.service.host, session.uid) if session else root
            fresh = type(host)(current, startup=False, guest_home=root)
            if moved and not dialog.error and not fresh.reverted_restore:
                if dialog.receipt:
                    # Prevent periodic saves and backups while the worker checks the new files.
                    fresh.archiving = True
                    try:
                        notice += dialog.release(program, source, target)
                    finally:
                        fresh.archiving = False
                    if study_root(program) != target:
                        raise StudyLocationError
                else:
                    notice += '原位置没有需要清理的文件。'
            elif moved:
                notice += '未清理原位置，请核对新库。'
            if session and session.expires <= time.time():
                # Large libraries may take longer to verify than the remaining login lifetime.
                fresh.close()
                fresh.deleteLater()
                session = None
                fresh = type(host)(root, startup=False, guest_home=root)
                notice += ' 登录已过期，请重新登录。'
        except Exception:
            host.session, host.profile_lock = browser, lock
            host.end_session()
            QMessageBox.critical(None, '学习库暂未打开',
                                 '请保留两个目录，检查磁盘连接、盘符及权限后重新打开软件。')
            app.quit()
            return
        fresh.setAttribute(Qt.WA_DontShowOnScreen, hidden)
        fresh.restoreGeometry(geometry)
        fresh.session, fresh.profile_lock = browser, lock
        fresh.account_state = host.account_state
        fresh.login_btn.setText(login_text)
        fresh.remember.setChecked(host.remember.isChecked())
        fresh.account_controls()
        new_page = fresh.account_page
        new_page.service = page.service
        new_page.resend_at, new_page.phone_resend_at = page.resend_at, page.phone_resend_at
        new_page.set_session(session, notice, remembered=page.remembered and not moved)
        app.station_window = fresh
        fresh.switch('account')
        fresh.show()
        new_page.toggle_storage(True)
        new_page.storage_panel.move_status.setText(notice)
        fresh.status.setText(notice)
        host.deleteLater()
    finally:
        dialog.deleteLater()
        app.setQuitOnLastWindowClosed(previous)
