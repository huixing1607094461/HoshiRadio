"""3.6.5.2 desktop account flows with simulated identities and isolated libraries."""
from dataclasses import replace
import sys
import time
import unittest
from unittest.mock import Mock, patch

import test_account365 as base
import test_profiles365 as profiles
from auth365 import AccountError, Expired, REBIND_REQUIRED

PHONE = '+86' + '139' + '0000' + '0100'
TARGET = PHONE[:-1] + '9'
CODE = '001234'


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class PhoneUI(base.library.Fixtures):
    launch = base.AccountUI.launch
    wait_for = base.AccountUI.wait_for
    follow_switch = base.AccountUI.follow_switch
    form = base.AccountUI.form

    def setUp(self):
        super().setUp()
        self.enterContext(patch('profiles365.protect', side_effect=profiles.fake_protect))
        # Reuse the old UI fixture without inheriting its test methods.
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'test.dpapi'))
        self.network = self.enterContext(patch('auth365.HTTPSConnection'))
        self.service = Mock(spec=base.AuthService, host=profiles.HOST)
        self.service.phone_login_enabled = self.service.phone_rebind_enabled = True
        self.service.logout.return_value = self.service.send_code.return_value = None
        self.service.send_phone_login.return_value = None
        self.service.send_rebind_email.return_value = self.service.send_rebind_phone.return_value = None
        self.enterContext(patch.object(base.AuthService, 'load', return_value=self.service))
        self.w = self.launch()
        self.w.resize(1120, 720)
        self.w.switch('account')
        self.page = self.w.account_page
        self.vault = self.page.store
        self.active = replace(profiles.session(), phone_status='已验证 · 尾号 0100', phone_verified=True)
        self.service.verify_phone_login.return_value = self.active
        self.service.verify_rebind_email.return_value = replace(
            self.active, token='reauth', refresh_token='rotated')
        self.service.verify_rebind_phone.return_value = replace(
            self.active, token='confirmed', refresh_token='final', phone_status='已验证 · 尾号 0109')

    def tearDown(self):
        self.network.assert_not_called()

    def send(self, form, *, confirm=True):
        from account_ui import QMessageBox
        with patch.object(QMessageBox, 'question',
                          return_value=QMessageBox.Yes if confirm else QMessageBox.No) as question:
            form.send.click()
        question.assert_called_once()
        text = question.call_args.args[2]
        self.assertIn('费用', text)
        self.assertNotIn(PHONE, text)
        self.assertNotIn(TARGET, text)

    def login_form(self):
        form = self.form(self.page.login)
        form.phone_tab.click()
        form.email.setText(PHONE)
        return form

    def test_disabled_fallback_and_registration_are_email_only(self):
        self.vault.save_method('phone')
        self.service.phone_login_enabled = False
        form = self.form(self.page.login)
        self.assertFalse(form.phone_tab.isEnabled())
        self.assertTrue(form.email_tab.isChecked())
        self.assertIn('尚未启用', form.tip.text())
        form.reject()
        self.service.phone_login_enabled = True
        form = self.form(self.page.register)
        self.assertEqual(form.method, 'email')
        form.email.setText(base.EMAIL)
        form.send.click()
        self.wait_for(lambda: form.code.isEnabled())
        self.service.send_code.assert_called_once_with(base.EMAIL, True)
        self.service.send_phone_login.assert_not_called()
        form.reject()

    def test_consent_neutral_feedback_and_independent_cooldowns(self):
        from account_ui import QLineEdit
        form = self.login_form()
        form.email.setText(PHONE[3:])
        self.send(form, confirm=False)
        self.service.send_phone_login.assert_not_called()
        self.send(form)
        self.wait_for(lambda: form.code.isEnabled())
        self.service.send_phone_login.assert_called_once_with(PHONE)
        self.assertGreater(self.page.phone_resend_at, time.monotonic() + 55)
        self.assertIn('若', form.message.text())
        self.assertNotIn(PHONE, form.message.text())
        self.assertEqual(form.code.echoMode(), QLineEdit.Password)
        form.code.setText(CODE)
        form.email_tab.click()
        self.assertFalse(form.code.text() or form.email.text() or form.sent_to)
        self.assertFalse(form.submit.isEnabled())
        self.assertTrue(form.send.isEnabled())
        form.phone_tab.click()
        self.assertFalse(form.send.isEnabled())
        form.reject()

    def test_trial_rejects_international_login_and_rebind_before_email_or_sms(self):
        from account_ui import PhoneDialog
        with patch('account_ui.QMessageBox.question') as confirm:
            form = self.login_form()
            self.assertIn('仅支持中国大陆', form.tip.text())
            form.email.setText(profiles.NUMBER)
            form.send.click()
            self.assertIn('仅支持中国大陆', form.message.text())
            self.service.send_phone_login.assert_not_called()
            form.reject()
            self.service.phone_login_enabled = False
            self.page.set_session(self.active, '')
            settings = self.form(self.page.settings)
            settings.rebind_phone.click()
            dialog = settings.findChild(PhoneDialog)
            self.assertIn('仅支持中国大陆', dialog.hint.text())
            dialog.number.setText(profiles.NUMBER)
            dialog.send.click()
            self.assertIn('仅支持中国大陆', dialog.message.text())
            self.service.send_rebind_email.assert_not_called()
            self.service.send_rebind_phone.assert_not_called()
            confirm.assert_not_called()
            self.assertEqual((self.page.phone_resend_at, self.page.resend_at), (0, 0))
            dialog.reject()
            settings.reject()

    def test_trial_restricts_first_binding_but_legacy_binding_keeps_international_numbers(self):
        from account_ui import PhoneDialog
        self.service.phone_binding_enabled = True
        self.service.phone_rebind_enabled = False
        self.service.send_phone_code.return_value = None
        self.page.set_session(profiles.session(), '')
        for trial in (True, False):
            self.service.phone_login_enabled = trial
            settings = self.form(self.page.settings)
            settings.bind_phone.click()
            dialog = settings.findChild(PhoneDialog)
            dialog.number.setText(profiles.NUMBER)
            if trial:
                self.assertIn('仅支持中国大陆', dialog.hint.text())
                with patch('account_ui.QMessageBox.question') as confirm:
                    dialog.send.click()
                    confirm.assert_not_called()
                self.assertIn('仅支持中国大陆', dialog.message.text())
                self.service.send_phone_code.assert_not_called()
            else:
                self.assertIn('国家或地区码', dialog.hint.text())
                self.send(dialog)
                self.wait_for(lambda: dialog.code.isEnabled())
                self.service.send_phone_code.assert_called_once_with(self.page.session, profiles.NUMBER)
            dialog.reject()
            settings.reject()

    def test_changed_target_and_closed_form_ignore_busy_results(self):
        form = self.login_form()
        with patch('account_ui.run_request') as run:
            self.send(form)
            self.assertFalse(form.email.isEnabled() or form.email_tab.isEnabled())
            pending = run.call_args.args[2]
            form.email.setText(TARGET)
            form.email.setText(PHONE)
            pending(None)
            self.assertFalse(form.sent_to or form.submit.isEnabled())
            self.page.phone_resend_at = 0
            form.update_buttons()
            self.send(form)
            run.call_args.args[2](None)
            form.code.setText(CODE)
            form.submit.click()
            verify = run.call_args.args[2]
            self.assertFalse(form.code.text())
            form.reject()
            verify(self.active)
        self.assertIsNone(self.page.session)
        self.assertFalse(self.vault.method_path.exists())

    def test_unavailable_or_timeout_never_claims_delivery(self):
        for error in ('短信登录服务尚未升级，请先用邮箱登录。', '请求超时，请稍后再试。'):
            self.service.send_phone_login.side_effect = AccountError(error)
            self.page.phone_resend_at = 0
            form = self.login_form()
            self.send(form)
            self.wait_for(lambda: not form.busy)
            self.assertEqual(form.message.text(), error)
            self.assertFalse(form.code.isEnabled() or form.sent_to)
            self.assertTrue(form.email_tab.isEnabled())
            form.reject()

    def test_late_login_result_is_discarded_after_ui_deadline(self):
        from account_flow365 import run_request
        received = []
        run_request(self.page, lambda: self.active, received.append, timeout=.001)
        self.wait_for(lambda: bool(received))
        self.assertIsInstance(received[0], AccountError)
        self.assertIn('超时', str(received[0]))

    def test_method_only_after_import_then_same_uid_email_switch(self):
        for import_choice in (None, True):
            self.page.phone_resend_at = 0
            form = self.login_form()
            self.send(form)
            self.wait_for(lambda: form.code.isEnabled())
            form.code.setText(CODE)
            with patch.object(self.page, 'choose_import', return_value=import_choice) as choose:
                form.submit.click()
                self.wait_for(lambda: choose.called)
                if import_choice is None:
                    self.assertIsNone(self.page.session)
                    self.assertFalse(self.vault.method_path.exists())
                else:
                    self.follow_switch()
        self.service.verify_phone_login.assert_called_with(PHONE, CODE)
        self.assertIs(self.page.session, self.active)
        self.assertEqual(self.vault.method_path.read_bytes(), b'phone')
        self.assertFalse(self.vault.path.exists())
        self.assertTrue((self.w.study_home / self.folder.relative_to(self.home)).exists())
        before = self.w
        form = self.form(self.page.switch_account)
        self.assertTrue(form.phone_tab.isChecked())
        self.assertFalse(form.email.text())
        form.email_tab.click()
        form.email.setText(base.EMAIL)
        form.send.click()
        self.wait_for(lambda: form.code.isEnabled())
        self.service.verify.return_value = replace(self.active, token='again')
        form.code.setText(CODE)
        form.submit.click()
        self.wait_for(lambda: self.page.session.token == 'again')
        self.assertEqual(self.vault.method_path.read_bytes(), b'email')
        self.assertIs(self.app.station_window, before)

    def rebind(self, remember=True):
        from account_ui import PhoneDialog
        with patch.object(self.page, 'choose_import', return_value=False):
            self.page.open_library(self.active, remember)
            self.follow_switch()
        settings = self.form(self.page.settings)
        self.assertTrue(settings.rebind_phone.isVisible())
        self.assertIn('0100', settings.phone.text())
        settings.rebind_phone.click()
        self.app.processEvents()
        dialog = settings.findChild(PhoneDialog)
        self.assertEqual(dialog.palette().color(dialog.backgroundRole()).alpha(), 255)
        dialog.number.setText(TARGET)
        dialog.send.click()
        self.wait_for(lambda: dialog.code.isEnabled())
        self.service.send_rebind_email.assert_called_once_with(self.active)
        dialog.code.setText(CODE)
        dialog.submit.click()
        self.wait_for(lambda: not dialog.busy)
        self.service.verify_rebind_email.assert_called_once_with(self.active, CODE, TARGET)
        self.service.send_rebind_phone.assert_not_called()
        self.assertFalse(dialog.code.text())
        return settings, dialog

    def test_two_step_rebind_rotates_session_but_keeps_library(self):
        settings, dialog = self.rebind()
        window = self.w
        self.assertIs(settings.session, self.page.session)
        self.assertEqual(self.vault.load(profiles.HOST), (self.active.uid, 'rotated'))
        self.send(dialog, confirm=False)
        self.service.send_rebind_phone.assert_not_called()
        self.send(dialog)
        self.wait_for(lambda: dialog.code.isEnabled())
        grant = self.service.verify_rebind_email.return_value
        self.service.send_rebind_phone.assert_called_once_with(grant, TARGET)
        self.assertFalse(dialog.send.isEnabled())
        dialog.code.setText(CODE)
        dialog.submit.click()
        self.wait_for(lambda: self.page.session.token == 'confirmed')
        self.service.verify_rebind_phone.assert_called_once_with(grant, TARGET, CODE)
        self.assertEqual(self.vault.load(profiles.HOST), (self.active.uid, 'final'))
        self.assertIs(self.w, window)
        self.assertIs(settings.session, self.page.session)
        self.assertIn('0109', settings.phone.text())
        self.assertNotIn(TARGET, settings.phone.text())
        self.assertFalse(self.vault.method_path.exists())
        settings.reject()

    def test_target_edit_discards_email_proof_and_sms(self):
        settings, dialog = self.rebind(remember=False)
        self.send(dialog)
        self.wait_for(lambda: dialog.code.isEnabled())
        dialog.code.setText(CODE)
        dialog.number.setText(PHONE)
        dialog.number.setText(TARGET)
        self.assertFalse(dialog.sms or dialog.code.text() or dialog.sent_to)
        self.assertFalse(dialog.submit.isEnabled())
        self.assertFalse(self.vault.path.exists())
        dialog.reject()
        self.assertIs(settings.session, self.page.session)
        self.assertEqual(self.page.session.token, 'reauth')
        settings.reject()

    def test_expired_grant_needs_fresh_email_proof(self):
        settings, dialog = self.rebind()
        dialog.deadline = time.monotonic() - 1
        dialog.update_buttons()
        self.assertFalse(dialog.sms or dialog.code.isEnabled())
        self.assertEqual(dialog.message.text(), REBIND_REQUIRED)
        self.service.send_rebind_phone.assert_not_called()
        dialog.reject()
        settings.reject()

    def test_wrong_uid_cannot_rotate_session_or_enable_sms(self):
        self.service.verify_rebind_email.return_value = replace(self.active, uid=profiles.SECOND)
        settings, dialog = self.rebind()
        self.assertIs(self.page.session, self.active)
        self.assertFalse(dialog.sms or dialog.code.isEnabled())
        self.assertIn('未能确认', dialog.message.text())
        self.service.logout.assert_not_called()
        dialog.reject()
        settings.reject()

    def test_session_expiry_discards_pending_change(self):
        _, dialog = self.rebind()
        self.service.send_rebind_phone.side_effect = Expired('已过期')
        self.send(dialog)
        self.follow_switch()
        self.assertIsNone(self.page.session)
        self.assertFalse(self.vault.path.exists())
