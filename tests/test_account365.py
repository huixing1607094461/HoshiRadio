"""No real account, email, or network needed for this suite."""
import json
from dataclasses import replace
import sys
import threading
import time
import unittest
import zipfile
from unittest.mock import Mock, patch

import test_library as library
from auth365 import AccountError, AuthService, CONFIG, Expired, Session

EMAIL = 'tester' + '@example.invalid'
PUBLIC = 'sb_publishable_' + 'x' * 24
KEY = 'test.' + 'y' * 25
CONFIGURATION = dict(project_ref='a' * 20, publishable_key=PUBLIC)
UID = '11111111-1111-4111-8111-111111111111'


class Client(library.Fixtures):
    def setUp(self):
        super().setUp()
        self.connect = self.enterContext(patch('auth365.HTTPSConnection'))
        self.conn = self.connect.return_value
        self.service = AuthService('unit.invalid', PUBLIC)

    def respond(self, status, body=None):
        response = self.conn.getresponse.return_value
        response.status = status
        response.read.return_value = json.dumps(body).encode() if body is not None else b''

    def test_host_and_client_key_only(self):
        self.assertIsNone(AuthService.load(self.home))
        config = self.home / CONFIG
        for bad in (dict(project_ref='../other'), dict(publishable_key='not-a-publishable-key'),
                    dict(secret='unexpected')):
            config.write_text(json.dumps(CONFIGURATION | bad), encoding='utf8')
            with self.assertRaises(AccountError):
                AuthService.load(self.home)
        config.write_text(json.dumps(CONFIGURATION), encoding='utf8')
        service = AuthService.load(self.home)
        self.assertEqual(service.host, 'a' * 20 + '.supabase.co')
        self.assertNotIn(PUBLIC, repr(service))
        self.connect.assert_not_called()

    def test_registration_is_explicit(self):
        self.respond(200, {})
        for register in (False, True):
            self.service.send_code(EMAIL, register)
            self.connect.assert_called_with('unit.invalid', timeout=12)
            method, path, body, headers = self.conn.request.call_args.args
            self.assertEqual((method, path), ('POST', '/auth/v1/otp'))
            self.assertEqual(json.loads(body), dict(email=EMAIL, create_user=register))
            self.assertNotIn('Authorization', headers)
            self.assertEqual(headers['apikey'], PUBLIC)

    def test_verify_profile_and_current_session_logout(self):
        user = dict(id=UID, email=EMAIL)
        self.respond(200, dict(user=user, access_token=KEY, expires_in=300))
        session = self.service.verify(EMAIL, '123456')
        _, path, body, _ = self.conn.request.call_args.args
        self.assertEqual(path, '/auth/v1/verify')
        self.assertEqual(json.loads(body), dict(email=EMAIL, token='123456', type='email'))
        self.assertNotIn(KEY, repr(session))
        self.assertNotIn(EMAIL, session.masked)
        self.respond(200, dict(id=UID, email=EMAIL, user_metadata=dict(display_name='星星')))
        updated = self.service.rename(session, '星星')
        self.assertEqual(updated.nickname, '星星')
        method, path, body, headers = self.conn.request.call_args.args
        self.assertEqual((method, path), ('PUT', '/auth/v1/user'))
        self.assertEqual(json.loads(body), dict(data=dict(display_name='星星')))
        self.assertEqual(headers['Authorization'], 'Bearer ' + KEY)
        self.respond(204)
        self.service.logout(updated)
        self.assertEqual(self.conn.request.call_args.args[:2], ('POST', '/auth/v1/logout?scope=local'))

    def test_invalid_input_and_expiry_never_contact_service(self):
        with self.assertRaises(AccountError):
            self.service.send_code('a b', False)
        with self.assertRaises(AccountError):
            self.service.verify(EMAIL, 'a123456')
        session = Session(EMAIL, '', KEY, 0)
        with self.assertRaises(AccountError):
            self.service.rename(session, '  ')
        with self.assertRaises(Expired):
            self.service.rename(session, '新名')
        self.connect.assert_not_called()

    def test_no_redirect_or_server_error_disclosure(self):
        for status in (301, 400, 403, 429, 500, 200):
            self.respond(status, dict(error=KEY))
            with self.assertRaises(AccountError) as caught:
                self.service.verify(EMAIL, '123456')
            self.assertNotIn(KEY, str(caught.exception))
        self.assertEqual(self.connect.call_count, 6)
        self.conn.getresponse.side_effect = TimeoutError(KEY)
        with self.assertRaisesRegex(AccountError, '连接失败'):
            self.service.send_code(EMAIL, False)
        self.conn.close.assert_called()

    def test_reject_malformed_session_and_mismatched_user(self):
        self.respond(200, dict(user=dict(id=UID, email='other' + EMAIL), access_token=KEY, expires_in=900))
        with self.assertRaises(AccountError):
            self.service.verify(EMAIL, '123456')
        self.conn.getresponse.return_value.read.return_value = b'not json'
        with self.assertRaises(AccountError):
            self.service.verify(EMAIL, '123456')


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class AccountUI(library.Fixtures):
    wait_for = library.Interface.wait_for

    def launch(self):
        from Hasu import Window, Qt
        from shiboken6 import isValid
        window = Window()
        window.setAttribute(Qt.WA_DontShowOnScreen)
        self.app.station_window = window
        self.addCleanup(lambda: self.app.station_window.close() if isValid(self.app.station_window) else None)
        window.show()
        self.app.processEvents()
        return window

    def follow_switch(self):
        self.wait_for(lambda: self.app.station_window is not self.w)
        self.w = self.app.station_window
        self.page = self.w.account_page
        self.app.processEvents()

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.network = self.enterContext(patch('auth365.HTTPSConnection'))
        self.w = self.launch()
        self.w.resize(1120, 720)
        self.w.nav['account'].click()
        self.w.account_page.overview_btn.trigger()
        self.app.processEvents()
        self.page = self.w.account_page
        self.service = Mock(spec=AuthService, host='test.invalid')
        self.service.send_code.return_value = None
        self.service.logout.return_value = None

    def form(self, control):
        from account_ui import AccountDialog
        control.click()
        self.app.processEvents()
        return next(d for d in self.page.findChildren(AccountDialog) if d.isVisible())

    def test_guest_no_service_and_navigation(self):
        self.assertEqual(self.w.current_page(), 'account')
        self.assertFalse(self.page.login.isEnabled())
        self.assertFalse(self.page.register.isEnabled())
        self.assertTrue(self.page.settings.isEnabled())
        self.assertIn('待接入', self.page.state.text())
        self.assertIs(self.page.views.currentWidget(), self.page.overview)
        self.assertEqual(self.page.overview.horizontalScrollBar().maximum(), 0)
        with patch('account_ui.QMessageBox.information') as info:
            self.page.settings.click()
            info.assert_called_once()
        self.w.nav['home'].click()
        self.assertEqual(self.w.current_page(), 'home')
        self.network.assert_not_called()

    def test_full_flow_and_no_session_in_backup_or_restart(self):
        self.page.service = self.service
        self.page.refresh()
        session = Session(EMAIL, '', KEY, time.time() + 300, UID)
        self.service.verify.return_value = session
        form = self.form(self.page.register)
        form.email.setText(EMAIL)
        form.send.click()
        self.wait_for(lambda: form.code.isEnabled())
        self.assertFalse(form.send.isEnabled())
        self.service.send_code.assert_called_once_with(EMAIL, True)
        form.code.setText('123456')
        with patch.object(self.page, 'choose_import', return_value=False):
            form.submit.click()
            self.follow_switch()
        self.assertIs(self.page.session, session)
        self.assertNotIn(EMAIL, self.page.identity.text())
        self.service.rename.return_value = replace(session, nickname='新名')
        form = self.form(self.page.settings)
        form.nickname.setText('新名')
        form.submit.click()
        self.wait_for(lambda: self.page.title.text() == '新名')
        (self.home / CONFIG).write_text(json.dumps(CONFIGURATION), encoding='utf8')
        archive = self.home / 'copy.zip'
        library.backup(self.home, archive)
        with zipfile.ZipFile(archive) as files:
            self.assertNotIn(CONFIG, files.namelist())
            for name in files.namelist():
                for private in (KEY, EMAIL, PUBLIC):
                    self.assertNotIn(private.encode(), files.read(name))
        self.w.close()
        self.assertIsNone(self.page.session)
        w = self.launch()
        self.assertIsNone(w.account_page.session)
        self.assertTrue(w.account_page.login.isEnabled())
        self.network.assert_not_called()

    def test_login_email_change_invalidates_code_and_cancel_ignores_late_reply(self):
        self.page.service = self.service
        self.page.refresh()
        form = self.form(self.page.login)
        form.email.setText(EMAIL)
        form.send.click()
        self.wait_for(lambda: form.code.isEnabled())
        self.service.send_code.assert_called_once_with(EMAIL, False)
        form.code.setText('123456')
        form.email.setText('new' + EMAIL)
        self.assertFalse(form.submit.isEnabled())
        self.assertFalse(form.code.text())
        form.reject()
        self.page.resend_at = 0
        form = self.form(self.page.login)
        form.email.setText(EMAIL)
        form.send.click()
        self.wait_for(lambda: form.code.isEnabled())
        release = threading.Event()
        self.service.verify.side_effect = lambda *_: (release.wait(2), Session(EMAIL, '', KEY, time.time()+60))[1]
        form.code.setText('123456')
        form.submit.click()
        form.reject()
        release.set()
        from PySide6.QtTest import QTest
        QTest.qWait(180)
        self.assertIsNone(self.page.session)

    def test_offline_logout_and_expiry(self):
        self.page.service = self.service
        session = Session(EMAIL, '小星', KEY, time.time() + 300, UID)
        with patch.object(self.page, 'choose_import', return_value=False):
            self.page.open_library(session, False)
        self.follow_switch()
        self.service.logout.side_effect = AccountError('offline')
        self.page.logout.click()
        self.follow_switch()
        self.assertIsNone(self.page.session)
        self.wait_for(lambda: not self.page.signing_out)
        self.assertIn('本机已退出', self.w.status.text())
        self.page.open_library(session, False)
        self.follow_switch()
        self.page.set_session(replace(session, expires=0), '')
        self.follow_switch()
        self.assertIsNone(self.page.session)
        self.assertIn('过期', self.w.status.text())
