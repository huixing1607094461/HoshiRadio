"""Minimal hosted Supabase Auth client. No credentials are written to disk."""
from dataclasses import dataclass, field
from http.client import HTTPSConnection, HTTPException
import json
import re
import time


class AccountError(Exception):
    """Only fixed, user-facing messages can cross into the UI."""


class Expired(AccountError):
    pass


EXPIRED = '登录已过期，请重新验证邮箱。'
INVALID = '账号服务返回异常，请稍后重试。'
CONFIG = 'account-service.json'


def valid_name(name):
    return isinstance(name, str) and 1 <= len(name) <= 20 and name.isprintable() and name == name.strip()


def valid_email(email):
    return (isinstance(email, str) and len(email) <= 254 and email.isprintable()
            and bool(re.fullmatch(r'[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+', email)))


@dataclass(frozen=True, repr=False)
class Session:
    email: str
    nickname: str
    token: str
    expires: float

    @property
    def masked(self):
        local, domain = self.email.rsplit('@', 1)
        return local[:1] + '***@' + domain


@dataclass(frozen=True)
class AuthService:
    host: str
    key: str = field(repr=False)

    @classmethod
    def load(cls, home):
        try:
            with (home / CONFIG).open('rb') as source:
                config = json.loads(source.read(4097))
                if source.tell() > 4096 or set(config) != {'project_ref', 'publishable_key'}:
                    raise ValueError
            ref, key = config['project_ref'], config['publishable_key']
            if not (re.fullmatch('[a-z0-9]{20}', ref)
                    and re.fullmatch('sb_publishable_[a-zA-Z0-9_-]{16,200}', key)):
                raise ValueError
            return cls(ref + '.supabase.co', key)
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
            conn.request(method, '/auth/v1/' + path, json.dumps(payload).encode(), headers)
            response = conn.getresponse()
            status = response.status
            if status == 429:
                raise AccountError('请求过于频繁，请稍后再试。')
            if status == 401 and session:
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
        if not valid_email(email) or not re.fullmatch('[0-9]{6,10}', code):
            raise AccountError('请填写邮箱中收到的数字验证码。')
        data = self._request('POST', 'verify', {'email': email, 'token': code, 'type': 'email'})
        token, ttl, user = data.get('access_token'), data.get('expires_in'), data.get('user')
        if not (isinstance(token, str) and re.fullmatch(r'[A-Za-z0-9._-]{1,16384}', token)
                and type(ttl) is int and 0 < ttl <= 604800 and isinstance(user, dict)
                and valid_email(user.get('email')) and user['email'].casefold() == email.casefold()):
            raise AccountError(INVALID)
        meta = user.get('user_metadata')
        name = meta.get('display_name') if isinstance(meta, dict) else None
        return Session(user['email'], name if valid_name(name) else '', token, time.time() + ttl)

    def rename(self, session, name):
        if not valid_name(name):
            raise AccountError('昵称应为 1 到 20 个可显示字符。')
        user = self._request('PUT', 'user', {'data': {'display_name': name}}, session)
        meta = user.get('user_metadata')
        if (user.get('email') != session.email or not isinstance(meta, dict)
                or meta.get('display_name') != name):
            raise AccountError(INVALID)
        return Session(session.email, name, session.token, session.expires)

    def logout(self, session):
        self._request('POST', 'logout?scope=local', {}, session)
