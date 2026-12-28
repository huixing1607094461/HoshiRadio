"""Supabase Auth transport. Persistence is opt-in and handled separately."""
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
import json
import re
import time
from uuid import UUID


class AccountError(Exception):
    """Only fixed, user-facing messages can cross into the UI."""


class Expired(AccountError):
    pass


EXPIRED = '登录已过期，请重新登录。'
INVALID = '账号服务返回异常，请稍后重试。'
CONFIG = 'account-service.json'
REFRESH = 'token?grant_type=refresh_token'
DELETION = 'hoshi_deletion_requested_at'
PHONE_DISABLED = '短信验证尚未启用，请联系发布者配置手机验证、短信服务并关闭自动确认。邮箱登录不受影响。'
PHONE_FORMAT = '请填写中国大陆 11 位手机号，或以 + 和国家或地区码开头的国际号码。'
PHONE_LOGIN_DISABLED = '手机号登录尚未启用，请使用邮箱登录。'
PHONE_LOGIN_FAILED = '未能完成短信登录，请核对号码和验证码，或改用邮箱登录。'
REBIND = '/functions/v1/hoshi-bind-sms/rebind-email'
CAPABILITIES = '/functions/v1/hoshi-bind-sms/capabilities'
REBIND_DISABLED = '换绑服务尚未启用，请联系发布者。当前绑定不变。'
REBIND_REQUIRED = '请先用原邮箱验证此账号。更改新号码或超过 5 分钟须重新验证。'
REBIND_SECONDS = 300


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


def normalize_phone(value):
    """Only unambiguous mainland mobile numbers may omit the calling code."""
    if not isinstance(value, str) or len(value) > 40:
        raise AccountError(PHONE_FORMAT)
    number = re.sub(r'(?<=[0-9])[ -]+(?=[0-9])', '', value.strip())
    if re.fullmatch(r'1[3-9][0-9]{9}', number):
        number = '+86' + number
    if not valid_phone(number) or (number.startswith('+86') and not re.fullmatch(r'\+861[3-9][0-9]{9}', number)):
        raise AccountError(PHONE_FORMAT)
    return number


def phone_number(user, field_name='phone'):
    raw = user.get(field_name)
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


def valid_code(code):
    return isinstance(code, str) and bool(re.fullmatch('[0-9]{6,10}', code))


@dataclass(frozen=True, repr=False)
class _Rebind:
    """Transient client-side guard only. The SMS hook must enforce the grant."""
    host: str
    uid: str
    old: bytes
    target: bytes
    deadline: float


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
    phone_verified: bool = False
    _rebind: _Rebind | None = None

    @property
    def masked(self):
        local, domain = self.email.rsplit('@', 1)
        return local[:1] + '***@' + domain


@dataclass(frozen=True)
class AuthService:
    host: str
    key: str = field(repr=False)
    phone_binding_enabled: bool = False
    phone_login_enabled: bool = False
    phone_rebind_enabled: bool = False

    @classmethod
    def load(cls, home):
        try:
            with (home / CONFIG).open('rb') as source:
                config = json.loads(source.read(4097))
                if source.tell() > 4096 or not isinstance(config, dict):
                    raise ValueError
                options = {name: config.pop(name, False) for name in
                           ('phone_binding_enabled', 'phone_login_enabled', 'phone_rebind_enabled')}
                if (not all(type(v) is bool for v in options.values())
                        or set(config) != {'project_ref', 'publishable_key'}):
                    raise ValueError
            ref, key = config['project_ref'], config['publishable_key']
            if not (re.fullmatch('[a-z0-9]{20}', ref)
                    and re.fullmatch('sb_publishable_[a-zA-Z0-9_-]{16,200}', key)):
                raise ValueError
            return cls(ref + '.supabase.co', key, **options)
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
            endpoint = path if path in (REBIND, CAPABILITIES) else '/auth/v1/' + path
            conn.request(method, endpoint, body, headers)
            response = conn.getresponse()
            status = response.status
            if status == 429:
                raise AccountError('请求过于频繁，请稍后再试。')
            if path == CAPABILITIES and status != 200:
                return {}
            if path == REBIND:
                if status in (404, 405):
                    raise AccountError(REBIND_DISABLED)
                if status in (400, 422):
                    raise AccountError('原邮箱验证失败，请检查验证码和新手机号后重试。')
                if status == 403:
                    raise AccountError('暂时无法换绑，请联系发布者确认服务配置。')
            if path == 'otp' and 'phone' in payload and status in (400, 403, 404, 409, 422):
                # Supabase returns a distinct 422 for unknown numbers with create_user=false.
                # The same neutral notice is shown for accepted and rejected destinations.
                return {}
            if path == 'verify' and payload.get('type') == 'sms' and 400 <= status < 500:
                raise AccountError(PHONE_LOGIN_FAILED)
            # An SMS hook may reject the recipient without invalidating the session.
            if (path == 'user' and payload and 'phone' in payload and status != 401
                    and not 200 <= status < 300):
                raise AccountError('未能发送短信。请核对号码，或联系发布者检查短信服务。')
            if ((status in (401, 403) and session) or
                    (path == REFRESH and status in (400, 401, 403, 422))):
                raise Expired(EXPIRED)
            if status in (400, 403, 422) and path == 'verify':
                raise AccountError('验证码错误或已过期，请检查后重试。')
            if status in (400, 403, 422) and path == 'otp':
                raise AccountError('暂时无法发送，请核对邮箱、登录方式或联系发布者。')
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
        if not valid_email(email) or not valid_code(code):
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
                       local_date(meta.get(DELETION)), phone_status(user),
                       bool(phone_number(user) and local_date(user.get('phone_confirmed_at'))))

    def _check_sms(self):
        # Auto-confirm would update a phone before any proof of possession.
        settings = self._request('GET', 'settings', None)
        providers = settings.get('external')
        if (not isinstance(providers, dict) or providers.get('phone') is not True
                or settings.get('phone_autoconfirm') is not False):
            raise AccountError(PHONE_DISABLED)

    @staticmethod
    def _confirmed_user(user, session, number):
        return (isinstance(user, dict) and user.get('id') == session.uid
                and valid_email(user.get('email')) and user['email'].casefold() == session.email.casefold()
                and bool(local_date(user.get('email_confirmed_at')))
                and bool(number) and phone_number(user) == number
                and bool(local_date(user.get('phone_confirmed_at')))
                and not user.get('is_anonymous') and not user.get('deleted_at'))

    def _confirmed_session(self, data, number, previous=None):
        """Require both the token response and the authenticated user to agree."""
        error = '未能确认原账号与手机号，请重新登录核对。' if previous else PHONE_LOGIN_FAILED
        try:
            active = self._session(data, email=previous.email if previous else None)
        except AccountError:
            raise AccountError(error) from None
        if (not active.refresh_token or (previous and active.uid != previous.uid)
                or not self._confirmed_user(data['user'], active, number)):
            raise AccountError(error)
        try:
            current = self._request('GET', 'user', None, active)
        except Expired:
            # Never invalidate the existing window because a candidate session failed.
            raise AccountError(error) from None
        if not self._confirmed_user(current, active, number):
            raise AccountError(error)
        return active

    def send_phone_login(self, number):
        if not self.phone_login_enabled:
            raise AccountError(PHONE_LOGIN_DISABLED)
        number = normalize_phone(number)
        if self._request('GET', CAPABILITIES, None).get('phone_login') is not True:
            raise AccountError('短信登录服务尚未升级，请先用邮箱登录。')
        self._check_sms()
        self._request('POST', 'otp', {'phone': number, 'channel': 'sms', 'create_user': False})

    def verify_phone_login(self, number, code):
        if not self.phone_login_enabled:
            raise AccountError(PHONE_LOGIN_DISABLED)
        number = normalize_phone(number)
        if not valid_code(code):
            raise AccountError('请填写短信中的数字验证码。')
        data = self._request('POST', 'verify', {'type': 'sms', 'phone': number, 'token': code})
        return self._confirmed_session(data, number)

    def _check_original(self, session):
        if not self.phone_rebind_enabled:
            raise AccountError(REBIND_DISABLED)
        if not valid_uid(session.uid) or session.expires <= time.time():
            raise Expired(EXPIRED)
        if not session.phone_verified or not valid_email(session.email):
            raise AccountError('请先通过原邮箱登录并绑定手机号。')

    def send_rebind_email(self, session):
        self._check_original(session)
        if self._request('GET', CAPABILITIES, None).get('phone_rebind') is not True:
            raise AccountError('手机号换绑服务尚未升级，请稍后重试。')
        self.send_code(session.email, False)

    def verify_rebind_email(self, session, code, number):
        self._check_original(session)
        number = normalize_phone(number)
        if not valid_code(code):
            raise AccountError('请填写原邮箱中的数字验证码。')
        # The project function validates and issues the grant. No client-only fallback.
        deadline = time.monotonic() + REBIND_SECONDS
        data = self._request('POST', REBIND, {'code': code, 'phone': number}, session)
        user = data.get('user')
        old = phone_number(user) if isinstance(user, dict) else ''
        if not old or phone_status(user) != session.phone_status or data.get('access_token') == session.token:
            raise AccountError('未能确认原账号，请重新登录后重试。')
        if old == number:
            raise AccountError('请填写与当前绑定不同的新号码。')
        active = self._confirmed_session(data, old, previous=session)
        proof = _Rebind(self.host, active.uid, sha256(old.encode()).digest(),
                        sha256(number.encode()).digest(), deadline)
        return replace(active, _rebind=proof)

    def _rebind_user(self, session, number):
        self._check_original(session)
        proof = session._rebind
        if (not proof or proof.host != self.host or proof.uid != session.uid
                or proof.target != sha256(number.encode()).digest() or time.monotonic() >= proof.deadline):
            raise AccountError(REBIND_REQUIRED)
        self._check_sms()
        current = self._request('GET', 'user', None, session)
        old = phone_number(current)
        if (not self._confirmed_user(current, session, old) or sha256(old.encode()).digest() != proof.old
                or time.monotonic() >= proof.deadline):
            raise AccountError(REBIND_REQUIRED)
        return current

    def send_rebind_phone(self, session, number):
        number = normalize_phone(number)
        current = self._rebind_user(session, number)
        user = self._request('PUT', 'user', {'phone': number, 'channel': 'sms'}, session)
        if (not self._confirmed_user(user, session, phone_number(current))
                or phone_number(user, 'new_phone') != number):
            raise AccountError('未能确认换绑请求，请重新登录核对。')

    def verify_rebind_phone(self, session, number, code):
        number = normalize_phone(number)
        if not valid_code(code):
            raise AccountError('请填写新号码收到的数字验证码。')
        current = self._rebind_user(session, number)
        if phone_number(current, 'new_phone') != number:
            raise AccountError('待验证的号码已变化，请重新发起换绑。')
        data = self._request('POST', 'verify', {'type': 'phone_change', 'phone': number, 'token': code})
        return self._confirmed_session(data, number, previous=session)

    def _phone_input(self, session, number):
        if not self.phone_binding_enabled:
            raise AccountError(PHONE_DISABLED)
        if not valid_uid(session.uid) or session.expires <= time.time():
            raise Expired(EXPIRED)
        if session.phone_status:
            raise AccountError('当前账号已有手机号，请核对绑定状态。')
        return normalize_phone(number)

    def send_phone_code(self, session, number):
        number = self._phone_input(session, number)
        self._check_sms()
        current = self._request('GET', 'user', None, session)
        if current.get('id') != session.uid or current.get('email') != session.email:
            raise AccountError(INVALID)
        if current.get('phone') or current.get('phone_confirmed_at'):
            raise AccountError('当前账号已有手机号，请重新登录核对。')
        user = self._request('PUT', 'user', {'phone': number, 'channel': 'sms'}, session)
        if (user.get('id') != session.uid or user.get('phone') or
                phone_number(user, 'new_phone') != number):
            raise AccountError('未能确认短信验证请求，请重新登录检查绑定状态。')

    def verify_phone(self, session, number, code):
        number = self._phone_input(session, number)
        if not valid_code(code):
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
