"""Hosted-auth contract tests. All destinations, identities and responses are synthetic."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from auth365 import (AccountError, AuthService, CAPABILITIES, CONFIG, Expired, PHONE_LOGIN_FAILED,
                     REBIND, REBIND_SECONDS, Session, normalize_phone)
from profiles365 import LoginStore, library

EMAIL = 'listener@example.invalid'
HOST = 'station.invalid'
PUBLIC = 'sb_publishable_' + 'x' * 24
UID = '11111111-1111-4111-8111-111111111111'
OTHER = UID.replace('1', '2')
PHONE = '+1' + '2025550100'
TARGET = '+1' + '2025550199'
CODE = '018625'
STAMP = '2026-12-15T00:00:00Z'
SETTINGS = {'external': {'phone': True}, 'phone_autoconfirm': False}
CAPS = {'phone_login': True, 'phone_rebind': True}


def user(number=PHONE, **overrides):
    return dict(id=UID, email=EMAIL, phone=number[1:], phone_confirmed_at=STAMP,
                email_confirmed_at=STAMP, user_metadata={'uid': OTHER}) | overrides


def tokens(profile, key='candidate'):
    return dict(access_token='sample.' + key, refresh_token='rotated.' + key,
                user=profile, expires_in=3600)


class Auth3652(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.connect = self.enterContext(patch('auth365.HTTPSConnection'))
        self.conn = self.connect.return_value
        self.service = AuthService(HOST, PUBLIC, phone_binding_enabled=True, phone_login_enabled=True,
                                   phone_rebind_enabled=True)
        self.active = Session(EMAIL, '', 'sample.first', time.time() + 3600, UID, 'sample.refresh',
                              phone_status='已验证 · 尾号 ' + PHONE[-4:], phone_verified=True)

    def responses(self, *items):
        self.conn.reset_mock()
        replies = []
        for item in items:
            status, data = item if isinstance(item, tuple) else (200, item)
            reply = Mock(status=status)
            reply.read.return_value = json.dumps(data).encode()
            replies.append(reply)
        self.conn.getresponse.side_effect = replies

    def assert_request(self, index, method, path, payload=None, session=None):
        verb, endpoint, body, headers = self.conn.request.call_args_list[index].args
        self.assertEqual((verb, endpoint), (method, path))
        self.assertEqual(json.loads(body) if body is not None else None, payload)
        self.assertEqual(headers['apikey'], PUBLIC)
        if session:
            self.assertEqual(headers['Authorization'], 'Bearer ' + session.token)
        else:
            self.assertNotIn('Authorization', headers)

    def reauthenticated(self):
        self.responses(tokens(user(), 'renew'), user())
        return self.service.verify_rebind_email(self.active, CODE, TARGET)

    def test_flags_are_independent_strict_and_off_for_existing_projects(self):
        config = self.home / CONFIG
        old = dict(project_ref='a' * 20, publishable_key=PUBLIC, phone_binding_enabled=True)
        config.write_text(json.dumps(old), encoding='utf8')
        service = AuthService.load(self.home)
        self.assertTrue(service.phone_binding_enabled)
        self.assertFalse(service.phone_login_enabled)
        self.assertFalse(service.phone_rebind_enabled)
        with self.assertRaises(AccountError):
            service.send_phone_login(PHONE)
        with self.assertRaises(AccountError):
            service.send_rebind_email(self.active)
        for key in ('phone_login_enabled', 'phone_rebind_enabled'):
            for value in (None, 1, 'true'):
                config.write_text(json.dumps(old | {key: value}), encoding='utf8')
                with self.assertRaises(AccountError):
                    AuthService.load(self.home)
            config.write_text(json.dumps(old | {key: True}), encoding='utf8')
            self.assertTrue(getattr(AuthService.load(self.home), key))
        self.connect.assert_not_called()

    def test_normalization_and_invalid_code_never_start_a_request(self):
        national = '138' + '00000000'
        for value in (national, ' 138 0000-0000 ', '+86 138-0000-0000'):
            self.assertEqual(normalize_phone(value), '+86' + national)
        self.assertEqual(normalize_phone('+1 202-555-0100'), PHONE)
        for value in (None, 42, '', '12345', '138', '+86' + '0' * 11, '1' * 11, '+１２３４５６７８',
                      '+' + '1' * 16, '++1 202-555-0100', PHONE + 'x', '+00' + '2' * 10):
            with self.assertRaises(AccountError):
                self.service.send_phone_login(value)
        for code in (None, 123456, '000', '12345a', '１２３４５６', '0' * 11):
            with self.assertRaises(AccountError):
                self.service.verify_phone_login(PHONE, code)
        self.connect.assert_not_called()

    def test_missing_deployment_stops_both_before_contact_data(self):
        for reply in ((404, {}), (405, {}), (201, CAPS), (500, {}), {}, {'phone_login': 1, 'phone_rebind': 'true'}):
            for send, value in ((self.service.send_phone_login, PHONE),
                                (self.service.send_rebind_email, self.active)):
                self.responses(reply)
                with self.assertRaisesRegex(AccountError, '尚未升级'):
                    send(value)
                self.assertEqual(self.conn.request.call_count, 1)
                self.assert_request(0, 'GET', CAPABILITIES)
        for unsafe in ({}, dict(SETTINGS, phone_autoconfirm=True), dict(SETTINGS, external={})):
            self.responses(CAPS, unsafe)
            with self.assertRaisesRegex(AccountError, '未启用'):
                self.service.send_phone_login(PHONE)
            self.assertEqual(self.conn.request.call_count, 2)

    def test_no_registration_or_number_disclosure_on_send(self):
        for reply in ({}, (400, {'msg': PHONE}), (403, {}), (404, {}), (409, {}),
                      (422, {'error_code': 'otp_disabled', 'msg': PHONE})):
            self.responses(CAPS, SETTINGS, reply)
            self.assertIsNone(self.service.send_phone_login('+1 202-555-0100'))
            self.assertEqual(self.conn.request.call_count, 3)
            self.assert_request(0, 'GET', CAPABILITIES)
            self.assert_request(1, 'GET', '/auth/v1/settings')
            self.assert_request(2, 'POST', '/auth/v1/otp', dict(phone=PHONE, channel='sms', create_user=False))
        for status, expected in ((429, '频繁'), (503, '暂不可用')):
            self.responses(CAPS, SETTINGS, (status, {'msg': PHONE}))
            with self.assertRaisesRegex(AccountError, expected) as error:
                self.service.send_phone_login(PHONE)
            self.assertNotIn(PHONE, str(error.exception))
        self.conn.getresponse.side_effect = TimeoutError(PHONE)
        with self.assertRaisesRegex(AccountError, '连接失败') as error:
            self.service.send_phone_login(PHONE)
        self.assertNotIn(PHONE, str(error.exception))

    def test_sms_and_email_open_same_uid_without_persisting_a_number(self):
        self.responses(tokens(user()), user())
        active = self.service.verify_phone_login(PHONE, CODE)
        self.assert_request(0, 'POST', '/auth/v1/verify', dict(phone=PHONE, token=CODE, type='sms'))
        self.assert_request(1, 'GET', '/auth/v1/user', session=active)
        self.assertTrue(active.phone_verified)
        self.assertEqual(active.phone_status, self.active.phone_status)
        self.assertNotIn(PHONE[1:], str(vars(active)))
        self.responses(tokens(user(), 'email'))
        by_email = self.service.verify(EMAIL, CODE)
        self.assertEqual(library(self.home, HOST, active.uid), library(self.home, HOST, by_email.uid))
        self.assertEqual(active.uid, UID)

    def test_wrong_sms_account_state_and_code_use_a_single_error(self):
        invalid = (user(id='bad'), user(phone_confirmed_at=None), user(email_confirmed_at=None),
                   user(number=TARGET), user(is_anonymous=True), user(email=''), user(deleted_at=STAMP))
        for reply in [(status, {'msg': PHONE}) for status in (400, 401, 403, 404, 422)] + [
                tokens(value) for value in invalid] + [dict(tokens(user()), refresh_token='')]:
            self.responses(reply)
            with self.assertRaises(AccountError) as error:
                self.service.verify_phone_login(PHONE, CODE)
            self.assertEqual(str(error.exception), PHONE_LOGIN_FAILED)
            self.assertNotIsInstance(error.exception, Expired)
        for current in (*invalid, user(id=OTHER), user(email='other@example.invalid')):
            self.responses(tokens(user()), current)
            with self.assertRaisesRegex(AccountError, PHONE_LOGIN_FAILED):
                self.service.verify_phone_login(PHONE, CODE)

    def test_rebind_uses_project_function_and_original_account_only(self):
        self.responses(CAPS, {})
        self.service.send_rebind_email(self.active)
        self.assert_request(0, 'GET', CAPABILITIES)
        self.assert_request(1, 'POST', '/auth/v1/otp', dict(email=EMAIL, create_user=False))
        for status in (400, 404, 405, 429, 502):
            self.responses((status, {'message': CODE + TARGET}))
            with self.assertRaises(AccountError) as caught:
                self.service.verify_rebind_email(self.active, CODE, TARGET)
            self.assertNotIn(CODE, str(caught.exception))
            self.assertNotIn(TARGET, str(caught.exception))
            self.assertEqual(self.conn.request.call_count, 1)
            self.assert_request(0, 'POST', REBIND, {'code': CODE, 'phone': TARGET}, self.active)
        for bad in (user(id=OTHER), user(email='wrong@example.invalid'), user(phone_confirmed_at=None),
                    user(number=TARGET), user(email_confirmed_at=None)):
            self.responses(tokens(bad), bad)
            with self.assertRaises(AccountError):
                self.service.verify_rebind_email(self.active, CODE, TARGET)

    def test_rebind_grant_is_bound_to_time_project_uid_and_target(self):
        with patch('auth365.time.monotonic', return_value=12):
            active = self.reauthenticated()
        self.responses()
        with patch('auth365.time.monotonic', return_value=13):
            for service, candidate, number in (
                    (self.service, self.active, TARGET),
                    (replace(self.service, host='other.invalid'), active, TARGET),
                    (self.service, replace(active, uid=OTHER), TARGET),
                    (self.service, active, PHONE),
                    (self.service, replace(active, expires=0), TARGET)):
                with self.assertRaises(AccountError):
                    service.send_rebind_phone(candidate, number)
                with self.assertRaises(AccountError):
                    service.verify_rebind_phone(candidate, number, CODE)
        with patch('auth365.time.monotonic', return_value=12 + REBIND_SECONDS):
            with self.assertRaises(AccountError):
                self.service.send_rebind_phone(active, TARGET)
        self.conn.request.assert_not_called()

    def test_sms_provider_rejection_preserves_session_but_unauthorized_expires(self):
        active = self.reauthenticated()
        self.responses(SETTINGS, user(), (403, {'msg': TARGET}))
        with self.assertRaisesRegex(AccountError, '未能发送短信') as error:
            self.service.send_rebind_phone(active, TARGET)
        self.assertNotIsInstance(error.exception, Expired)
        self.assertNotIn(TARGET, str(error.exception))
        for replies in ((SETTINGS, user(), (401, {})), (SETTINGS, (403, {}))):
            self.responses(*replies)
            with self.assertRaises(Expired):
                self.service.send_rebind_phone(active, TARGET)

    def test_rebind_requires_pending_destination_and_same_verified_uid(self):
        active = self.reauthenticated()
        pending = user(new_phone=TARGET[1:])
        self.responses(SETTINGS, user(), pending)
        self.service.send_rebind_phone(active, TARGET)
        self.assert_request(2, 'PUT', '/auth/v1/user', dict(phone=TARGET, channel='sms'), active)
        for wrong in (user(), user(new_phone=PHONE), dict(pending, id=OTHER), dict(pending, phone=TARGET)):
            self.responses(SETTINGS, wrong)
            with self.assertRaises(AccountError):
                self.service.verify_rebind_phone(active, TARGET, CODE)
            self.assertEqual(self.conn.request.call_count, 2)
        for bad in (user(), user(TARGET, id=OTHER), user(TARGET, phone_confirmed_at=None)):
            self.responses(SETTINGS, pending, tokens(bad), bad)
            with self.assertRaises(AccountError):
                self.service.verify_rebind_phone(active, TARGET, CODE)
        self.responses(SETTINGS, pending, tokens(user(TARGET)), user(TARGET))
        updated = self.service.verify_rebind_phone(active, TARGET, CODE)
        self.assert_request(2, 'POST', '/auth/v1/verify', dict(type='phone_change', phone=TARGET, token=CODE))
        self.assertEqual(updated.uid, self.active.uid)
        self.assertTrue(updated.phone_status.endswith(TARGET[-4:]))
        self.assertIsNone(updated._rebind)
        self.assertNotEqual(updated.refresh_token, active.refresh_token)

    def test_only_method_enum_is_saved_and_dpapi_does_not_include_grant(self):
        active = self.reauthenticated()
        store = LoginStore(self.home)
        self.assertEqual(store.last_method(), 'email')
        self.assertFalse(store.save_method(PHONE))
        self.assertTrue(store.save_method('phone'))
        self.assertEqual(store.method_path.read_bytes(), b'phone')
        self.assertFalse(store.path.exists())
        with patch('profiles365.protect', return_value=b'protected') as vault:
            store.save(HOST, active)
            self.assertEqual(json.loads(vault.call_args.args[0]),
                             dict(host=HOST, uid=UID, refresh=active.refresh_token))
        store.forget()
        self.assertEqual(store.last_method(), 'phone')
        store.method_path.write_bytes(b'phone   ')
        self.assertEqual(store.last_method(), 'email')
        self.assertTrue(store.save_method('email'))
        self.assertEqual(store.method_path.read_bytes(), b'email')

    def test_mobile_contract_references_and_authentication(self):
        spec = yaml.safe_load((ROOT / 'docs/specs/auth3652.openapi.yaml').read_text('utf8'))
        paths = spec['paths']
        self.assertIn(CAPABILITIES, paths)
        self.assertIn(REBIND, paths)
        self.assertIn('bearerAuth', paths[REBIND]['post']['security'][0])
        self.assertNotIn('bearerAuth', paths[CAPABILITIES]['get'].get('security', spec['security'])[0])
        for route in ('otp', 'verify', 'settings', 'user', 'token', 'logout'):
            self.assertIn('/auth/v1/' + route, paths)
        seen = set()
        for path in paths.values():
            for operation in path.values():
                name = operation['operationId']
                self.assertNotIn(name, seen)
                seen.add(name)
        def check(value):
            if isinstance(value, dict):
                if '$ref' in value:
                    target = spec
                    for key in value['$ref'].removeprefix('#/').split('/'):
                        target = target[key]
                for item in value.values():
                    check(item)
            elif isinstance(value, list):
                for item in value:
                    check(item)
        check(spec)
