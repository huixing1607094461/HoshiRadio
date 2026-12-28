"""Supabase Auth transport. Persistence is opt-in and handled separately."""
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from http.client import HTTPSConnection, HTTPException
import json
import re
import time
from uuid import UUID


class AccountError(Exception):
    """Only fixed, user-facing messages can cross into the UI."""


class Expired(AccountError):
    pass


EXPIRED = '登录已过期，请重新验证邮箱。'
INVALID = '账号服务返回异常，请稍后重试。'
CONFIG = 'account-service.json'
REFRESH = 'token?grant_type=refresh_token'
DELETION = 'hoshi_deletion_requested_at'
PHONE_DISABLED = '短信验证尚未启用，请联系发布者配置手机验证、短信服务并关闭自动确认。邮箱登录不受影响。'
PHONE_FORMAT = '请使用国际号码格式，以 + 和国家或地区码开头，共 8 到 15 位数字。'


def valid_name(name):
    return isinstance(name, str) and 1 <= len(name) <= 20 and name.isprintable() and name == name.strip()


def valid_email(email):
    return (isinstance(email, str) and len(email) <= 254 and email.isprintable()
            and bool(re.fullmatch(r'[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+', email)))


def valid_uid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value and UUID(value).int != 0
    except ValueError:
        return False


def valid_token(token):
    return isinstance(token, str) and bool(re.fullmatch(r'[A-Za-z0-9._~-]{1,16384}', token))


def valid_phone(value):
    return isinstance(value, str) and bool(re.fullmatch(r'\+[1-9][0-9]{7,14}', value))


def phone_number(user):
    raw = user.get('phone')
    if isinstance(raw, str):
        value = raw if raw.startswith('+') else '+' + raw
        if valid_phone(value):
            return value
    return ''


def phone_status(user):
    number = phone_number(user)
    if number and local_date(user.get('phone_confirmed_at')):
        return '已验证 · 尾号 ' + number[-4:]
    return '已有号码，暂不可更换' if user.get('phone') else ''


def local_date(value):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo:
            return stamp.astimezone().date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    return ''


@dataclass(frozen=True, repr=False)
class Session:
    email: str
    nickname: str
    token: str
    expires: float
    uid: str = ''
    refresh_token: str = ''
    registered: str = ''
    deletion_requested: str = ''
    phone_status: str = ''

    @property
    def masked(self):
        local, domain = self.email.rsplit('@', 1)
        return local[:1] + '***@' + domain


@dataclass(frozen=True)
class AuthService:
    host: str
    key: str = field(repr=False)
    phone_binding_enabled: bool = False

    @classmethod
    def load(cls, home):
        try:
            with (home / CONFIG).open('rb') as source:
                config = json.loads(source.read(4097))
                if source.tell() > 4096 or not isinstance(config, dict):
                    raise ValueError
                phones = config.pop('phone_binding_enabled', False)
                if type(phones) is not bool or set(config) != {'project_ref', 'publishable_key'}:
                    raise ValueError
            ref, key = config['project_ref'], config['publishable_key']
            if not (re.fullmatch('[a-z0-9]{20}', ref)
                    and re.fullmatch('sb_publishable_[a-zA-Z0-9_-]{16,200}', key)):
                raise ValueError
            return cls(ref + '.supabase.co', key, phones)
        except FileNotFoundError:
            return None
        except (OSError, TypeError, ValueError, RecursionError):
            raise AccountError('账号配置无效，请联系发布者。') from None

    def _request(self, method, path, payload, session=None):
        headers = {'apikey': self.key, 'Content-Type': 'application/json'}
        if session:
            if time.time() >= session.expires:
                raise Expired(EXPIRED)
            headers['Authorization'] = 'Bearer ' + session.token
        # One HTTPS connection per action. Never follow redirects or share cookies
        # with the browser, teaching services or other sign-ins.
        conn = HTTPSConnection(self.host, timeout=12)
        try:
            body = None if payload is None else json.dumps(payload).encode()
            conn.request(method, '/auth/v1/' + path, body, headers)
            response = conn.getresponse()
            status = response.status
            if status == 429:
                raise AccountError('请求过于频繁，请稍后再试。')
            if ((status in (401, 403) and session) or
                    (path == REFRESH and status in (400, 401, 403, 422))):
                raise Expired(EXPIRED)
            if status in (400, 403, 422) and path == 'verify':
                raise AccountError('验证码错误或已过期，请检查后重试。')
            if status in (400, 403, 422) and path == 'otp':
                raise AccountError('暂时无法发送，请核对邮箱、登录方式或联系发布者。')
            if path == 'user' and payload and 'phone' in payload and not 200 <= status < 300:
                raise AccountError('未能发送短信。请核对号码，或联系发布者检查短信服务。')
            if not 200 <= status < 300:
                raise AccountError('账号服务暂不可用，请稍后再试。')
            raw = response.read(65537)
            if len(raw) > 65536:
                raise AccountError(INVALID)
            data = json.loads(raw or b'{}')
            if not isinstance(data, dict) or 'error' in data:
                raise AccountError(INVALID)
            return data
        except (OSError, HTTPException):
            raise AccountError('连接失败，请检查网络后重试。') from None
        except (ValueError, RecursionError):
            raise AccountError(INVALID) from None
        finally:
            conn.close()

    def send_code(self, email, register):
        if not valid_email(email):
            raise AccountError('请输入有效的邮箱地址。')
        self._request('POST', 'otp', {'email': email, 'create_user': register})

    def verify(self, email, code):
        if not valid_email(email) or not re.fullmatch('[0-9]{6,10}', code):
            raise AccountError('请填写邮箱中收到的数字验证码。')
        data = self._request('POST', 'verify', {'email': email, 'token': code, 'type': 'email'})
        return self._session(data, email=email)

    def refresh(self, uid, refresh_token):
        if not valid_uid(uid) or not valid_token(refresh_token):
            raise Expired(EXPIRED)
        data = self._request('POST', REFRESH, {'refresh_token': refresh_token})
        return self._session(data, uid=uid)

    @staticmethod
    def _session(data, *, email=None, uid=None):
        token, ttl, user = data.get('access_token'), data.get('expires_in'), data.get('user')
        refresh = data.get('refresh_token', '')
        if not (valid_token(token) and (valid_token(refresh) or (not uid and refresh == ''))
                and type(ttl) is int and 0 < ttl <= 604800 and isinstance(user, dict)
                and valid_uid(user.get('id')) and valid_email(user.get('email'))
                and (email is None or user['email'].casefold() == email.casefold())):
            raise AccountError(INVALID)
        if uid and user['id'] != uid:
            raise Expired(EXPIRED)
        meta = user['user_metadata'] if isinstance(user.get('user_metadata'), dict) else {}
        name = meta.get('display_name')
        expires = time.time() + ttl
        if 'expires_at' in data:
            if type(data['expires_at']) is not int:
                raise AccountError(INVALID)
            expires = min(expires, data['expires_at'])
            if expires <= time.time():
                raise Expired(EXPIRED)
        return Session(user['email'], name if valid_name(name) else '', token, expires,
                       user['id'], refresh, local_date(user.get('created_at')),
                       local_date(meta.get(DELETION)), phone_status(user))

    def _phone_input(self, session, number):
        if not self.phone_binding_enabled:
            raise AccountError(PHONE_DISABLED)
        if not valid_uid(session.uid) or session.expires <= time.time():
            raise Expired(EXPIRED)
        if session.phone_status:
            raise AccountError('当前账号已有手机号，暂不支持换绑。')
        if not valid_phone(number):
            raise AccountError(PHONE_FORMAT)

    def send_phone_code(self, session, number):
        self._phone_input(session, number)
        # An auto-confirming project would update the number before any SMS check.
        settings = self._request('GET', 'settings', None)
        providers = settings.get('external')
        if (not isinstance(providers, dict) or providers.get('phone') is not True
                or settings.get('phone_autoconfirm') is not False):
            raise AccountError(PHONE_DISABLED)
        current = self._request('GET', 'user', None, session)
        if current.get('id') != session.uid or current.get('email') != session.email:
            raise AccountError(INVALID)
        if current.get('phone') or current.get('phone_confirmed_at'):
            raise AccountError('当前账号已有手机号，暂不支持换绑。')
        user = self._request('PUT', 'user', {'phone': number, 'channel': 'sms'}, session)
        if (user.get('id') != session.uid or user.get('phone') or
                phone_number({'phone': user.get('new_phone')}) != number):
            raise AccountError('未能确认短信验证请求，请重新登录检查绑定状态。')

    def verify_phone(self, session, number, code):
        self._phone_input(session, number)
        if not re.fullmatch('[0-9]{6,10}', code):
            raise AccountError('请填写短信中的数字验证码。')
        data = self._request('POST', 'verify', {'type': 'phone_change', 'phone': number, 'token': code})
        user = data.get('user')
        if (not isinstance(user, dict) or user.get('id') != session.uid or phone_number(user) != number
                or not local_date(user.get('phone_confirmed_at'))):
            raise AccountError('未能核实绑定结果，请重新登录查看。')
        return self._session(data, email=session.email, uid=session.uid)

    def _update(self, session, key, value):
        user = self._request('PUT', 'user', {'data': {key: value}}, session)
        meta = user.get('user_metadata')
        if (user.get('id') != session.uid or user.get('email') != session.email
                or not isinstance(meta, dict) or meta.get(key) != value):
            raise AccountError(INVALID)

    def rename(self, session, name):
        if not valid_name(name):
            raise AccountError('昵称应为 1 到 20 个可显示字符。')
        self._update(session, 'display_name', name)
        return replace(session, nickname=name)

    def request_deletion(self, session):
        # This is a user-editable request for manual review. Never authorize
        # deletion from metadata or ship an administrative key to the desktop.
        stamp = datetime.now(timezone.utc).isoformat()
        self._update(session, DELETION, stamp)
        return replace(session, deletion_requested=local_date(stamp))

    def logout(self, session):
        self._request('POST', 'logout?scope=local', {}, session)
