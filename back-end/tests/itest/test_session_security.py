"""Credential lifecycle in isolated PostgreSQL tables. No outgoing email."""
import os
from types import SimpleNamespace
from unittest.mock import Mock

from psycopg2.pool import ThreadedConnectionPool
import pytest

from core.auth import session
from core.auth.session import Session
from core.errors.exceptions import NotFound
from handlers import user_handler
from integrations.db import db_util


@pytest.mark.skipif(not os.getenv('TEST_DATABASE_URL'), reason='PostgreSQL required')
def test_sign_in_logout_recovery_and_consumption(monkeypatch):
    pool = ThreadedConnectionPool(1, 1, os.environ['TEST_DATABASE_URL'])
    monkeypatch.setattr(db_util, '_pgpool', pool)
    monkeypatch.setattr(session, 'repository_for', Mock())
    session.repository_for.return_value.get.side_effect = lambda name: SimpleNamespace(
        user_id=int(name.split('/')[1]))
    try:
        with db_util.connection() as connection, connection.cursor() as cursor:
            cursor.execute('CREATE TEMP TABLE sessions '
                           '(sid text PRIMARY KEY, user_id integer NOT NULL, expiration bigint NOT NULL)')
            cursor.execute('CREATE TEMP TABLE verification_codes (email text PRIMARY KEY, code text NOT NULL)')
        old, current, other = Session.create(1), Session.create(1), Session.create(2)
        assert Session.from_sid(old.sid).user.user_id == 1
        Session.revoke_other_sessions(1, current)
        with pytest.raises(NotFound):
            Session.from_sid(old.sid)
        assert Session.from_sid(current.sid).user.user_id == 1
        Session.revoke_other_sessions(1)
        with pytest.raises(NotFound):
            Session.from_sid(current.sid)
        other.revoke()
        with pytest.raises(NotFound):
            Session.from_sid(other.sid)
        address = 'player@example.org'
        first = user_handler.generate_verification_code(address)
        second = user_handler.generate_verification_code(address.upper())
        assert not user_handler.verify_code(address, first)
        assert user_handler.verify_code(address, second)
        assert user_handler.verify_code(address, second, consume=True)
        assert not user_handler.verify_code(address, second, consume=True)
    finally:
        pool.closeall()
