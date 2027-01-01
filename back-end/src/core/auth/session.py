import time
import uuid

from core.errors.exceptions import NotFound, Unauthenticated
from integrations.db import run_sql_with_param, run_sql_with_param_and_fetch_one
from models.model_user import ModelUser
from repositories.resource_repository import repository_for


class Session:
    def __init__(self, sid: str, user_id: int, expiration: int):
        self.sid = sid
        self.expiration = expiration
        self.user = repository_for(ModelUser).get(f'users/{user_id}')

    def is_valid(self):
        return self.expiration > int(time.time())

    def revoke(self):
        run_sql_with_param('DELETE FROM sessions WHERE sid=%(sid)s', {'sid': self.sid})
        self.expiration = 0

    @staticmethod
    def revoke_other_sessions(user_id: int, current=None):
        # Password recovery has no authenticated session to retain. A signed-in
        # password change may keep this device only, never a supplied user ID.
        sql = 'DELETE FROM sessions WHERE user_id=%(user_id)s'
        params = {'user_id': user_id}
        if current is not None and current.user.user_id == user_id:
            sql += ' AND sid<>%(sid)s'
            params['sid'] = current.sid
        run_sql_with_param(sql, params)

    @classmethod
    def from_sid(cls, sid: str):
        row = run_sql_with_param_and_fetch_one(
            'SELECT user_id, expiration FROM sessions WHERE sid=%(sid)s',
            {'sid': sid})
        if row is None:
            raise NotFound('Session not found')
        user_id, expiration = row
        if expiration <= int(time.time()):
            raise Unauthenticated('请重新登陆')
        return cls(sid, user_id, expiration)

    @classmethod
    def create(cls, user_id: int, validity_day: int = 90):
        now = int(time.time())
        expiration = now + validity_day * 24 * 60 * 60
        # Preserve existing session format but generate a fresh random ID for
        # each login. Never refresh an expired or previously logged credential.
        sid = str(uuid.uuid4())
        run_sql_with_param(
            'WITH old AS (DELETE FROM sessions WHERE user_id=%(user_id)s '
            'AND expiration<=%(now)s) '
            'INSERT INTO sessions (sid, user_id, expiration) '
            'VALUES (%(sid)s, %(user_id)s, %(expiration)s)',
            {'sid': sid, 'user_id': user_id, 'expiration': expiration, 'now': now})
        return cls(sid, user_id, expiration)
