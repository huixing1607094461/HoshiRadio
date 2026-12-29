"""3.6.5.1 account isolation, opt-in persistence and local migration."""
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch
import zipfile

import test_account365 as base
import test_library as library
from ai_usage362 import UsageStore
from auth365 import AccountError, AuthService, DELETION, Expired, Session
from profiles365 import AVATAR, LoginStore, has_guest_data, import_guest, library as account_library
from review354 import grade_card

HOST = 'unit.invalid'
FIRST = base.UID
SECOND = FIRST.replace('1', '2')
RENEW = 'test-renew-' + 'z' * 30
NUMBER = '+1' + '2025550100'


def session(uid=FIRST):
    return Session(base.EMAIL, '听众', 'test.' + uid, time.time() + 600, uid, RENEW, '2024-02-29')


def fake_protect(raw, *, decrypt=False):
    if decrypt and not raw.startswith(b'test-only:'):
        raise ValueError
    return raw[10:][::-1] if decrypt else b'test-only:' + raw[::-1]


class Accounts(library.Fixtures):
    respond = base.Client.respond

    def setUp(self):
        super().setUp()
        self.conn = self.enterContext(patch('auth365.HTTPSConnection')).return_value
        self.service = AuthService(HOST, base.PUBLIC)
        self.user = dict(id=FIRST, email=base.EMAIL, created_at='2024-02-29T12:00:00Z',
                         user_metadata=dict(display_name='测试', uid=SECOND))
        self.reply = dict(user=self.user, access_token=base.KEY, refresh_token=RENEW, expires_in=3600)

    def test_verify_requires_valid_server_id_not_metadata(self):
        for value in (None, 'other', '../guest', 7, '0' * 36):
            self.respond(200, dict(self.reply, user=dict(self.user, id=value)))
            with self.assertRaises(AccountError):
                self.service.verify(base.EMAIL, '123456')
        self.respond(200, self.reply)
        active = self.service.verify(base.EMAIL, '123456')
        self.assertEqual((active.uid, active.registered), (FIRST, '2024-02-29'))
        self.assertNotIn(RENEW, repr(active))
        self.assertNotEqual(account_library(self.home, HOST, FIRST),
                            account_library(self.home, 'other.invalid', FIRST))

    def test_rotation_and_rejected_credentials(self):
        self.respond(200, dict(self.reply, refresh_token='rotated'))
        active = self.service.refresh(FIRST, RENEW)
        self.assertEqual(active.refresh_token, 'rotated')
        method, path, body, headers = self.conn.request.call_args.args
        self.assertEqual((method, path), ('POST', '/auth/v1/token?grant_type=refresh_token'))
        self.assertEqual(json.loads(body), {'refresh_token': RENEW})
        self.assertNotIn('Authorization', headers)
        with self.assertRaises(Expired):
            self.service.refresh(SECOND, RENEW)
        for status in (400, 401, 403, 422):
            self.respond(status, dict(error=RENEW))
            with self.assertRaises(Expired) as error:
                self.service.refresh(FIRST, RENEW)
            self.assertNotIn(RENEW, str(error.exception))

    def test_rename_and_manual_deletion_require_confirmed_result(self):
        active = session()
        self.respond(200, dict(self.user, id=SECOND))
        with self.assertRaises(AccountError):
            self.service.rename(active, '测试')
        with self.assertRaises(AccountError):
            self.service.request_deletion(active)
        with patch('auth365.datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime(2025, 3, 1, 12, tzinfo=timezone.utc)
            stamp = clock.now.return_value.isoformat()
            self.respond(200, dict(self.user, user_metadata={DELETION: stamp}))
            result = self.service.request_deletion(active)
        method, path, body, _ = self.conn.request.call_args.args
        self.assertEqual((method, path), ('PUT', '/auth/v1/user'))
        self.assertEqual(json.loads(body), {'data': {DELETION: stamp}})
        self.assertEqual(result.deletion_requested, '2025-03-01')
        self.assertEqual(result.refresh_token, RENEW)

    def test_sms_disabled_by_default_and_autoconfirm_stops_before_phone_submission(self):
        config = self.home / base.CONFIG
        config.write_text(json.dumps(base.CONFIGURATION), encoding='utf8')
        self.assertFalse(AuthService.load(self.home).phone_binding_enabled)
        config.write_text(json.dumps(dict(base.CONFIGURATION, phone_binding_enabled=1)), encoding='utf8')
        with self.assertRaises(AccountError):
            AuthService.load(self.home)
        config.write_text(json.dumps(dict(base.CONFIGURATION, phone_binding_enabled=True)), encoding='utf8')
        service = AuthService.load(self.home)
        active = session()
        with self.assertRaisesRegex(AccountError, '未启用'):
            self.service.send_phone_code(active, NUMBER)
        for number in ('', NUMBER[1:], '+01', '+８６１２３４５６７８', '+' + '1' * 16):
            with self.assertRaises(AccountError):
                service.send_phone_code(active, number)
        with self.assertRaises(AccountError):
            service.send_phone_code(replace(active, phone_status='已验证'), NUMBER)
        self.conn.request.assert_not_called()
        for settings in ({}, {'external': {'phone': False}, 'phone_autoconfirm': False},
                         {'external': {'phone': True}, 'phone_autoconfirm': True}):
            self.respond(200, settings)
            with self.assertRaisesRegex(AccountError, '未启用'):
                service.send_phone_code(active, NUMBER)
            self.assertEqual(self.conn.request.call_args.args[:3], ('GET', '/auth/v1/settings', None))

    def test_phone_change_uses_authenticated_user_and_requires_confirmed_number(self):
        service = replace(self.service, phone_binding_enabled=True)
        settings = dict(external=dict(phone=True), phone_autoconfirm=False)
        active = session()
        for bad in (dict(self.user, id=SECOND), dict(self.user, phone='existing')):
            with patch.object(AuthService, '_request', side_effect=[settings, bad]) as calls:
                with self.assertRaises(AccountError):
                    service.send_phone_code(active, NUMBER)
                self.assertEqual(calls.call_count, 2)
        pending = dict(self.user, new_phone=NUMBER[1:])
        with patch.object(AuthService, '_request', side_effect=[settings, self.user, pending]) as calls:
            service.send_phone_code(active, NUMBER)
            self.assertEqual(calls.call_args_list[1].args, ('GET', 'user', None, active))
            calls.assert_called_with('PUT', 'user', dict(phone=NUMBER, channel='sms'), active)
        user = dict(self.user, phone=NUMBER[1:], phone_confirmed_at='2025-02-01T00:00:00Z')
        for bad in (dict(user, id=SECOND), dict(user, phone=NUMBER[:-1] + '9'),
                    dict(user, phone_confirmed_at=None), dict(user, email='other' + base.EMAIL)):
            self.respond(200, dict(self.reply, user=bad))
            with self.assertRaises(AccountError) as raised:
                service.verify_phone(active, NUMBER, '123456')
            self.assertNotIn(NUMBER, str(raised.exception))
        self.respond(200, dict(self.reply, user=user, refresh_token='after-sms'))
        confirmed = service.verify_phone(active, NUMBER, '123456')
        self.assertIn(NUMBER[-4:], confirmed.phone_status)
        self.assertNotIn(NUMBER, confirmed.phone_status)
        self.assertEqual(confirmed.refresh_token, 'after-sms')
        method, path, body, _ = self.conn.request.call_args.args
        self.assertEqual((method, path), ('POST', '/auth/v1/verify'))
        self.assertEqual(json.loads(body), dict(type='phone_change', phone=NUMBER, token='123456'))

    def test_vault_scope_backup_corruption_and_encryption_failure(self):
        active = session()
        vault = LoginStore(self.home)
        with patch('profiles365.protect', side_effect=OSError):
            with self.assertRaises(AccountError):
                vault.save(HOST, active)
            self.assertFalse(vault.path.exists())
        with patch('profiles365.protect', side_effect=fake_protect):
            vault.save(HOST, active)
            self.assertEqual(vault.load(HOST), (FIRST, RENEW))
            raw = vault.path.read_bytes()
            self.assertNotIn(RENEW.encode(), raw)
            self.assertEqual(set(json.loads(fake_protect(raw, decrypt=True))), {'host', 'uid', 'refresh'})
            with self.assertRaises(Expired):
                vault.load('other.invalid')
            target = self.home / 'guest.zip'
            library.backup(self.home, target)
            with zipfile.ZipFile(target) as archive:
                self.assertFalse(any('dpapi' in f for f in archive.namelist()))
            vault.path.write_bytes(b'damaged')
            with self.assertRaises(Expired):
                vault.load(HOST)
            vault.forget()
            self.assertIsNone(vault.load(HOST))

    def test_import_stages_snapshot_first_never_overwrites_and_rolls_back(self):
        media = self.home / '下载视频' / 'source.mp4'
        media.parent.mkdir()
        media.write_bytes(b'synthetic')
        target = account_library(self.home, HOST, FIRST)
        with patch('profiles365.archive35.backup', side_effect=OSError):
            with self.assertRaises(OSError):
                import_guest(self.home, HOST, FIRST)
        self.assertFalse(target.exists())
        with patch('profiles365.shutil.copy2', side_effect=OSError):
            with self.assertRaises(OSError):
                import_guest(self.home, HOST, FIRST)
        self.assertFalse(target.exists())
        self.assertTrue(any((self.home / '学习备份').glob('*.zip')))
        self.assertEqual(media.read_bytes(), b'synthetic')
        target.mkdir()
        marker = target / 'notes'
        marker.write_text('keep', encoding='utf8')
        with self.assertRaises(AccountError):
            import_guest(self.home, HOST, FIRST)
        self.assertEqual(marker.read_text('utf8'), 'keep')

    def test_rotation_settings_and_archives_alone_do_not_prompt_guest_import(self):
        import rolling460
        empty = self.home / 'empty'
        empty.mkdir()
        rolling460.save(empty, 1, 3)
        self.assertFalse(has_guest_data(empty))
        backups = empty / '学习备份'
        backups.mkdir(exist_ok=True)
        library.backup(self.home, backups / 'previous.zip')
        self.assertFalse(has_guest_data(empty))
        (empty / '自定义词库.tsv').write_bytes(b'test')
        self.assertTrue(has_guest_data(empty))

    def test_copy_guest_learning_records_without_inheriting_rotation_ownership(self):
        import rolling460
        rolling460.save(self.home, 1, 1)
        guest_zip = rolling460.run(self.home)
        config = self.home / 'rolling460.json'
        before = config.read_bytes(), guest_zip.read_bytes()
        snapshot = import_guest(self.home, HOST, FIRST)
        account = account_library(self.home, HOST, FIRST)
        self.assertTrue((account / 'lessons' / self.folder.name / 'audio.wav').is_file())
        self.assertFalse((account / config.name).exists())
        self.assertEqual(rolling460.load(account).days, 0)
        self.assertFalse(list((account / '学习备份').glob('*.zip')))
        for path in (snapshot, guest_zip):
            with zipfile.ZipFile(path) as archive:
                self.assertNotIn(config.name, archive.namelist())
                self.assertFalse(any(name.startswith('学习备份/') for name in archive.namelist()))
        rolling460.save(account, 3, 1)
        first = rolling460.run(account)
        second = rolling460.run(account)
        self.assertFalse(first.exists())
        self.assertEqual(second.parent, account / '学习备份')
        self.assertTrue(second.is_file())
        self.assertTrue(snapshot.is_file())
        self.assertEqual((config.read_bytes(), guest_zip.read_bytes()), before)


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Handoff(library.Fixtures):
    launch = base.AccountUI.launch
    wait_for = base.AccountUI.wait_for
    follow_switch = base.AccountUI.follow_switch
    form = base.AccountUI.form

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'test.dpapi'))
        self.enterContext(patch('profiles365.protect', side_effect=fake_protect))
        self.service = Mock(spec=AuthService, host=HOST)
        self.service.logout.return_value = None
        self.enterContext(patch.object(AuthService, 'load', return_value=self.service))
        self.w = self.launch()
        self.w.switch('account')
        self.page = self.w.account_page
        self.vault = self.page.store

    def enter(self, active, *, remember=False, copy=False):
        with patch.object(self.page, 'choose_import', return_value=copy):
            self.page.open_library(active, remember)
            self.follow_switch()
        self.wait_for(lambda: not self.page.signing_out)
        self.assertEqual(self.w.study_home, account_library(self.home, HOST, active.uid))
        self.assertIs(self.page.session, active)

    def test_guest_two_accounts_reopen_and_review_isolation(self):
        from recording import folder_for
        video = self.home / '下载视频' / '测试.mp4'
        video.parent.mkdir()
        video.write_bytes(b'local video')
        info = dict(title='访客课程', source=str(video), row=1, position=4200, learned=['0|こんにちは。'])
        library.update_info(self.folder, info)
        library.write(self.folder / 'notebook35.json', {'0|こんにちは。': {'zh': '你好'}})
        for name in ('lines.json', 'asr353.json', 'ocr353.json'):
            library.write(self.folder / name, {'old': 1})
        (self.home / '自定义词库.tsv').write_text('测试词条\t阅读\t测试', encoding='utf8')
        self.w.ai_usage.record('单句', '测试', 22)
        with closing(self.w.connect_cards()) as db, db:
            db.execute("INSERT INTO cards(id,lesson,source,word,base,pos,days) VALUES(1,?,?,'食べ','食べる','动词',7)",
                       (self.folder.name, str(video)))
            db.commit()
            grade_card(db, 1, 3, int(time.time()))
            due = db.execute('SELECT due FROM cards').fetchone()[0]
        old = self.w
        old.session = Mock(name='bilibili')
        bili = old.session
        old.login_btn.setText('已登录 · 退出')
        self.enter(session(), copy=True)
        home = self.w.study_home
        self.assertTrue(old.retired)
        self.assertIs(self.w.session, bili)
        self.assertEqual(self.w.login_btn.text(), '已登录 · 退出')
        self.assertEqual(self.w.today.entries[0]['position'], 4200)
        self.assertEqual(self.w.today.info['mastered'], 1)
        self.assertEqual(self.page.achievements[2].text(), '1 词')
        self.assertEqual(self.w.ai_usage.report()['day_tokens'], 22)
        self.assertEqual(self.w.location, home / '下载视频')
        self.assertEqual(self.w.preference_file.parent, home)
        self.assertEqual(self.w.terms.rows[0][2], '测试词条')
        folder = home / 'lessons' / self.folder.name
        moved_video = home / '下载视频' / video.name
        self.assertEqual(moved_video.read_bytes(), video.read_bytes())
        self.assertEqual(Path(self.w.today.entries[0]['source']), moved_video)
        self.assertEqual(library.read(self.folder / 'course35.json', {}), info)
        self.assertEqual(folder_for(str(moved_video), home=home).parent.parent, home)
        for name in ('notebook35.json', 'lines.json', 'asr353.json', 'ocr353.json'):
            self.assertEqual((folder / name).read_bytes(), (self.folder / name).read_bytes())
        with closing(self.w.connect_cards()) as db:
            record = db.execute('SELECT source,due FROM cards').fetchone()
            self.assertEqual((Path(record[0]), record[1]), (moved_video, due))
            self.assertEqual(db.execute('SELECT count(*) FROM reviews354').fetchone()[0], 1)
        library.update_info(folder, dict(title='账号一', position=5300))
        self.enter(session(SECOND))
        self.assertFalse(self.w.today.entries)
        self.assertFalse(self.w.db_path.exists())
        self.assertFalse(self.w.location.exists())
        self.assertFalse(self.w.ai_usage.path.exists())
        self.assertFalse(any(row[2] == '测试词条' for row in self.w.terms.rows))
        self.assertEqual(self.w.today.info['mastered'], 0)
        self.assertEqual(self.page.achievements[1].text(), '0 天')
        self.w.ai_usage.record('单句', '测试', 37)
        self.enter(session())
        self.assertEqual(self.w.today.entries[0]['position'], 5300)
        self.assertEqual(self.w.ai_usage.report()['day_tokens'], 22)
        self.page.sign_out()
        self.follow_switch()
        self.assertEqual(self.w.study_home, self.home)
        self.assertEqual(self.w.today.entries[0]['position'], 4200)
        self.assertEqual(self.w.today.entries[0]['title'], '访客课程')
        self.assertIs(self.w.session, bili)

    def test_restart_online_rotation_and_logout(self):
        first = session()
        self.enter(first, remember=True)
        self.assertTrue(self.vault.path.exists())
        self.w.close()
        rotated = replace(first, refresh_token='rotated')
        self.service.refresh.return_value = rotated
        self.w = self.launch()
        self.follow_switch()
        self.assertEqual(self.w.current_page(), 'home')
        self.assertIs(self.page.session, rotated)
        self.service.refresh.assert_called_once_with(FIRST, RENEW)
        self.assertEqual(self.vault.load(HOST), (FIRST, 'rotated'))
        self.page.renew_at = 0
        self.service.refresh.return_value = replace(rotated, refresh_token='again')
        self.page.expire()
        self.wait_for(lambda: not self.page.refreshing)
        self.assertEqual(self.vault.load(HOST), (FIRST, 'again'))
        self.page.sign_out()
        self.follow_switch()
        self.assertFalse(self.vault.path.exists())
        self.w.close()
        self.w = self.launch()
        self.assertIsNone(self.w.account_page.session)
        self.assertEqual(self.service.refresh.call_count, 2)

    def test_switching_libraries_closes_both_sections_without_transferring_the_draft(self):
        from appearance450 import Settings, load
        from test_appearance450 import picture
        picture(self.home / '访客.png', '#8844ff')
        media = self.home / '下载视频'
        media.mkdir()
        (media / '访客.wav').write_bytes((self.folder / 'audio.wav').read_bytes())
        self.page.appearance_btn.click()
        draft = self.w.appearance.dialog
        draft.themes['dark'].click()
        draft.request(Settings(folder=str(self.home), name='访客.png'))
        self.wait_for(lambda: draft.slide is not None)
        self.page.downloads_btn.click()
        downloads = self.page.downloads
        self.wait_for(lambda: not downloads.busy)
        self.assertEqual([item.name for item in downloads.items], ['访客.wav'])
        self.assertTrue(draft.isVisible() and downloads.isVisible())

        self.enter(session())
        self.assertTrue(draft.closed and downloads.closed)
        self.assertTrue(self.page.overview.isVisible())
        self.assertFalse(self.page.appearance_btn.isChecked() or self.page.downloads_btn.isChecked())
        self.assertIsNone(self.w.appearance.dialog)
        self.assertEqual(self.w.appearance.settings, Settings())
        self.assertEqual(load(self.home), Settings(theme='dark'))
        self.page.downloads_btn.click()
        self.wait_for(lambda: not self.page.downloads.busy)
        self.assertFalse(self.page.downloads.items)

    def test_failed_restart_stays_guest_and_rejects_late_response(self):
        active = session()
        self.w.close()
        self.vault.save(HOST, active)
        self.service.refresh.side_effect = AccountError('离线')
        self.w = self.launch()
        self.wait_for(lambda: not self.w.account_page.restoring)
        self.assertEqual(self.w.study_home, self.home)
        self.assertTrue(self.w.pages.isVisible())
        self.assertIsNone(self.w.account_page.session)
        self.assertFalse(self.vault.path.exists())
        self.w.close()
        release = threading.Event()
        self.service.refresh.side_effect = lambda *_: (release.wait(3), active)[1]
        self.vault.save(HOST, active)
        self.w = self.launch()
        self.assertFalse(self.w.pages.isVisible())
        self.w.close()
        release.set()
        from PySide6.QtTest import QTest
        QTest.qWait(200)
        self.assertIsNone(self.w.account_page.session)
        self.assertIs(self.app.station_window, self.w)

    def test_stale_background_results_and_busy_expiry(self):
        from PySide6.QtTest import QTest
        active = session()
        self.enter(active, remember=True)
        old = self.w
        self.w.checking_account = True
        self.page.sign_out()
        self.assertIs(self.page.session, active)
        self.page.force_guest()
        self.assertFalse(self.w.pages.isVisible())
        self.assertFalse(self.vault.path.exists())
        self.w.checking_account = False
        self.page.expire()
        self.follow_switch()
        old.emit('status', 'stale result')
        QTest.qWait(180)
        self.assertNotIn('stale', self.w.status.text())
        self.assertEqual(self.w.study_home, self.home)
        self.assertIsNone(self.page.session)

    def test_phone_ui_opt_in_confirmation_throttle_and_rotation(self):
        from PySide6.QtWidgets import QMessageBox
        from account_ui import PhoneDialog
        active = session()
        self.enter(active, remember=True)
        self.service.phone_binding_enabled = False
        form = self.form(self.page.settings)
        with patch.object(QMessageBox, 'information') as unavailable:
            form.bind_phone.click()
            unavailable.assert_called_once()
        self.service.send_phone_code.assert_not_called()
        form.reject()
        self.service.phone_binding_enabled = True
        self.service.send_phone_code.return_value = None
        confirmed = replace(active, token='after-sms', refresh_token='rotated', phone_status='已验证 · 尾号 0100')
        self.service.verify_phone.return_value = confirmed
        form = self.form(self.page.settings)
        form.bind_phone.click()
        dialog = form.findChild(PhoneDialog)
        dialog.number.setText(NUMBER)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
            dialog.send.click()
        self.service.send_phone_code.assert_not_called()
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            dialog.send.click()
        self.wait_for(lambda: dialog.code.isEnabled())
        self.service.send_phone_code.assert_called_once_with(active, NUMBER)
        self.assertFalse(dialog.send.isEnabled())
        dialog.code.setText('123456')
        dialog.number.setText(NUMBER[:-1] + '9')
        self.assertFalse(dialog.submit.isEnabled())
        self.assertFalse(dialog.code.text())
        self.page.phone_resend_at = 0
        dialog.number.setText(NUMBER)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            dialog.send.click()
        self.wait_for(lambda: dialog.code.isEnabled())
        dialog.code.setText('123456')
        dialog.submit.click()
        self.wait_for(lambda: self.page.session is confirmed)
        self.wait_for(lambda: self.service.logout.called)
        self.service.logout.assert_called_once_with(active)
        self.assertTrue(form.bind_phone.isHidden())
        self.app.processEvents()
        self.assertTrue(form.phone.isVisible())
        self.assertGreaterEqual(form.phone.width(), form.phone.fontMetrics().horizontalAdvance(form.phone.text()))
        self.assertIn('0100', form.phone.text())
        self.assertEqual(self.vault.load(HOST), (FIRST, 'rotated'))
        self.assertNotIn(NUMBER.encode(), self.vault.path.read_bytes())
        form.reject()

    def test_same_uid_keeps_current_window_and_does_not_reimport(self):
        self.enter(session())
        window = self.w
        active = replace(session(), token='replacement')
        with patch.object(self.page, 'choose_import') as ask:
            self.page.open_library(active, False)
            ask.assert_not_called()
        self.assertIs(self.app.station_window, window)
        self.assertIs(self.page.session, active)
        self.service.logout.assert_not_called()

    def test_local_crop_long_profile_and_manual_request(self):
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtCore import QPointF
        from PySide6.QtWidgets import QMessageBox
        from avatar365 import Crop, read_image
        active = replace(session(), nickname='あ' * 20, email='t@' + ('example.' * 23) + 'invalid')
        self.enter(active)
        self.w.resize(1000, 700)
        self.app.processEvents()
        self.assertIn(FIRST, self.page.profile.text())
        self.assertIn(active.registered, self.page.profile.text())
        self.assertEqual(self.page.title.accessibleName(), active.nickname)
        self.assertEqual(self.page.identity.accessibleName(), active.masked)
        self.assertTrue(self.page.overview.isVisible())
        self.assertEqual(self.page.overview.horizontalScrollBar().maximum(), 0)
        image = QImage(300, 100, QImage.Format_RGB32)
        image.fill(QColor('blue'))
        image.setText('comment', 'local test')
        for y in range(100):
            for x in range(100):
                image.setPixelColor(x, y, QColor('red'))
        crop = Crop(image)
        crop.zoom(150)
        crop.center = QPointF(30, 45)
        crop.clamp()
        path = self.w.study_home / AVATAR
        crop.save(path)
        saved = read_image(path)
        self.assertEqual((saved.width(), saved.height()), (320, 320))
        self.assertEqual(saved.pixelColor(160, 160), QColor('red'))
        self.assertFalse(saved.text('comment'))
        self.page.refresh()
        self.service.request_deletion.return_value = replace(active, deletion_requested='2024-03-01')
        form = self.form(self.page.settings)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
            form.delete_request.click()
            self.service.request_deletion.assert_not_called()
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            form.delete_request.click()
        self.wait_for(lambda: bool(self.page.session.deletion_requested))
        self.assertIn('待人工核对', self.page.state.text())
        self.assertTrue(path.exists())
        form = self.form(self.page.settings)
        self.assertFalse(form.delete_request.isEnabled())
        form.reject()
        target = self.home / 'zip.zip'
        library.backup(self.w.study_home, target, allow_empty=True)
        with zipfile.ZipFile(target) as archive:
            self.assertNotIn(AVATAR, archive.namelist())
            self.assertNotIn('account365.dpapi', archive.namelist())
