"""A dedicated, optionally persistent Edge profile. Only the login flag is returned to Qt."""
from contextlib import contextmanager
from pathlib import Path
import tempfile
import time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, Error as BrowserError

PORTAL='https://passport.bilibili.com/login'
STATUS="""async () => {
 const c=new AbortController(),timer=setTimeout(()=>c.abort(),4500);
 try {
   const r=await fetch('https://api.bilibili.com/x/web-interface/nav',
     {credentials:'include',cache:'no-store',signal:c.signal});
   if(!r.ok)return null;
   const b=(await r.json()).data?.isLogin;
   return typeof b==='boolean'?b:null;
 } catch {return null} finally {clearTimeout(timer)}
}"""

def login_flag(page):
    u=urlsplit(page.url)
    if u.scheme!='https' or u.hostname not in ('passport.bilibili.com','www.bilibili.com','bilibili.com','m.bilibili.com'):
        return None
    try:return page.evaluate(STATUS)
    except BrowserError:return None

@contextmanager
def edge(profile=None,visible=False):
    with sync_playwright() as pw:
        opts=dict(channel='msedge',headless=not visible,args=['--mute-audio'])
        if profile:
            ctx=pw.chromium.launch_persistent_context(str(profile),accept_downloads=False,**opts)
            try:yield ctx.pages[0] if ctx.pages else ctx.new_page()
            finally:
                try:ctx.close()
                except BrowserError:pass
        else:
            browser=pw.chromium.launch(**opts)
            try:yield browser.new_page()
            finally:browser.close()

import os
import re
import shutil
import threading
from PySide6.QtCore import QLockFile,QTimer
from PySide6.QtWidgets import QMessageBox
from design import Check

def data_root():
    return Path(os.environ['LOCALAPPDATA'])/'Hasu'/'BiliLogin'

class SavedProfile:
    """Edge manages the profile contents. The only application index is a folder name."""
    def __init__(self,root,name):
        if not re.fullmatch(r'edge-[a-z0-9_]{8,32}',name):
            raise ValueError('登录目录标识无效')
        self.root=root
        self.path=root/name
        self.name=str(self.path)
        self.index=root/'active.txt'

    @classmethod
    def create(cls,root):
        folder=Path(tempfile.mkdtemp(prefix='edge-',dir=root))
        return cls(root,folder.name)

    @classmethod
    def load(cls,root):
        index=root/'active.txt'
        if not index.exists():return None
        profile=cls(root,index.read_text('ascii').strip())
        profile.verify()
        return profile

    def verify(self):
        if (self.path.is_symlink() or self.path.is_junction() or not self.path.is_dir()
                or self.path.resolve().parent!=self.root.resolve()):
            raise ValueError('无法确认专用登录目录')

    def commit(self):
        self.verify()
        tmp=self.index.with_suffix('.new')
        tmp.write_text(self.path.name,encoding='ascii')
        tmp.replace(self.index)

    def cleanup(self):
        # Only remove this app's own dedicated, generated directory on explicit logout.
        if self.path.exists():
            self.verify()
            shutil.rmtree(self.path)
        if self.index.exists() and self.index.read_text('ascii').strip()==self.path.name:
            self.index.unlink()

def verify_session(path,emit):
    result=None
    try:
        with edge(path) as tab:
            tab.goto('https://www.bilibili.com/robots.txt',wait_until='domcontentloaded',timeout=12000)
            result=login_flag(tab)
    except Exception:
        result=None
    emit('account_check',result)

def sign_in(stop,emit,root=None,previous=None):
    directory=previous
    confirmed=False
    info='未完成登录，可继续使用本地学习功能'
    try:
        if not directory:
            directory=SavedProfile.create(root) if root else tempfile.TemporaryDirectory(prefix='hasu-bili-',ignore_cleanup_errors=True)
        with edge(directory.name,visible=True) as tab:
            tab.goto(PORTAL,wait_until='domcontentloaded',timeout=35000)
            deadline=time.monotonic()+300
            while not stop.is_set() and not tab.is_closed():
                if time.monotonic()>deadline:
                    info='登录等待超时，请重试';break
                if login_flag(tab) is True:
                    confirmed=True
                    time.sleep(.6)
                    break
                tab.wait_for_timeout(2000)
        if confirmed and not stop.is_set():
            info='B 站已登录 · 仅本次运行有效'
            if isinstance(directory,SavedProfile):
                directory.commit()
                info='已记住 B 站登录，下次启动将自动验证'
            emit('login_result',(directory,info))
            return
    except BrowserError:
        info='登录窗口已关闭或无法连接，请检查 Edge 和网络后重试'
    except (OSError,ValueError):
        info='无法保存本机登录资料，请检查目录权限或取消勾选「记住登录」'
    except Exception:
        info='未完成登录，请重试'
    if directory and not previous:
        try:directory.cleanup()
        except (OSError,ValueError):info='未登录，临时资料清理失败，请关闭独立 Edge 窗口'
    emit('login_result',(None,'登录已取消' if stop.is_set() else info))

class BiliAccount:
    def init_account(self,btn):
        self.session=None
        self.logging_in=self.checking_account=False
        self.profile_lock=None
        self.account_state=None
        self.remember=Check('记住登录')
        self.remember.setChecked(True)
        self.remember.setToolTip('在当前 Windows 用户下保留絵星☆放送部独立的 Edge 会话。共用电脑可在登录前取消勾选。')
        self.login_btn=btn('B 站登录',self.account_action)
        self.login_btn.setToolTip('在 B 站官方页面扫码或使用密码登录。点击已登录按钮可退出并清除本机资料。')

    def profile(self):
        return self.session.name if self.session else None

    def lock_profile(self):
        if self.profile_lock:return True
        root=data_root()
        root.mkdir(parents=True,exist_ok=True)
        lock=QLockFile(str(root/'session.lock'))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            self.status.setText('专用登录目录正被占用或不可写。请关闭另一个絵星☆放送部窗口，或取消勾选后临时登录。')
            return False
        self.profile_lock=lock
        return True

    def unlock_profile(self):
        if self.profile_lock:self.profile_lock.unlock();self.profile_lock=None

    def restore_account(self):
        try:
            if not (data_root()/'active.txt').exists():return
            if not self.lock_profile():return
            self.session=SavedProfile.load(data_root())
            if self.session:self.check_account()
            else:self.unlock_profile()
        except (OSError,ValueError,KeyError):
            self.unlock_profile()
            self.status.setText('无法读取已保存的登录状态。可点击「B 站登录」重新验证。')

    def check_account(self):
        self.checking_account=True
        self.login_btn.setText('验证登录中…')
        self.account_controls()
        threading.Thread(target=verify_session,args=(self.profile(),self.emit),daemon=True).start()

    def account_controls(self):
        enabled=self.start.isEnabled() and not self.checking_account
        self.login_btn.setEnabled(enabled or self.logging_in)
        self.remember.setEnabled(enabled and self.session is None)
        self.save_video.setEnabled(enabled)

    def finish_check(self,result):
        self.checking_account=False
        self.account_state=result
        self.account_controls()
        if result is True:
            self.login_btn.setText('已登录 · 退出')
            msg='已恢复 B 站登录，可以读取高清画质'
        elif result is False:
            self.login_btn.setText('重新登录')
            msg='B 站登录已过期，请点「重新登录」或清除本机登录'
        else:
            self.login_btn.setText('登录待确认')
            msg='暂时无法验证 B 站登录。已保留会话，点「登录待确认」可重试。'
        if self.start.isEnabled() and not self.rows:self.status.setText(msg)
        if self.close_after:QTimer.singleShot(0,self.close)

    def account_action(self):
        if self.logging_in:
            self.stop.set();self.login_btn.setEnabled(False)
            self.status.setText('正在关闭登录窗口…');return
        if self.checking_account or not self.start.isEnabled() or self.downloading:return
        if self.session:
            box=QMessageBox(self)
            box.setWindowTitle('管理 B 站登录')
            box.setText('退出会清除絵星☆放送部专用的本机登录资料，不影响日常 Edge、已下载的视频和学习记录。')
            forget=box.addButton('退出并清除',QMessageBox.DestructiveRole)
            retry=box.addButton('重新验证',QMessageBox.ActionRole)
            renew=box.addButton('打开官方登录页',QMessageBox.ActionRole)
            cancel=box.addButton('取消',QMessageBox.RejectRole)
            box.setDefaultButton(cancel);box.exec()
            if box.clickedButton()==forget:
                self.end_session(forget=True);return
            if box.clickedButton()==retry:
                self.check_account();return
            if box.clickedButton()!=renew:return
        if not self.available():return
        root=None
        if self.remember.isChecked():
            try:
                if not self.lock_profile():return
                root=data_root()
                if not self.session:
                    try:self.session=SavedProfile.load(root)
                    except ValueError:pass
            except (OSError,KeyError):
                self.unlock_profile()
                self.status.setText('无法写入本机登录目录。取消勾选「记住登录」可临时登录。');return
        self.logging_in=True;self.busy(True);self.end.setEnabled(False)
        self.login_btn.setEnabled(True);self.login_btn.setText('取消登录')
        self.status.setText('请在 Edge 的 B 站官方页面扫码或选择密码登录，成功后自动返回。')
        threading.Thread(target=sign_in,args=(self.stop,self.emit,root,self.session),daemon=True).start()

    def end_session(self,forget=False):
        if self.session and (forget or not isinstance(self.session,SavedProfile)):
            try:self.session.cleanup()
            except (OSError,ValueError):
                if forget:
                    self.status.setText('清理未完成。请关掉絵星☆放送部的独立 Edge 窗口，再点退出并清除。');return
        self.session=None;self.unlock_profile()
        self.login_btn.setText('B 站登录')
        self.account_controls()
        if forget:self.status.setText('已退出并清除絵星☆放送部的本机 B 站登录资料')

    def finish_login(self,result):
        directory,msg=result
        if directory:
            self.session=directory;self.account_state=True
        if not self.session:self.unlock_profile()
        self.logging_in=False
        self.busy(False)
        self.login_btn.setText(('已登录 · 退出' if self.account_state is True else '登录待确认') if self.session else 'B 站登录')
        self.status.setText(msg)
        if self.close_after:QTimer.singleShot(0,self.close)

