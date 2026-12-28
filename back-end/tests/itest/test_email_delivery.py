"""Real gRPC and PostgreSQL, with both outbound email transports intercepted."""
import json
import os
from email import message_from_bytes, policy
from unittest.mock import Mock

import grpc
from psycopg2.pool import ThreadedConnectionPool
import pytest

from app.protos import san11_platform_pb2 as pb
from app.protos.san11_platform_pb2_grpc import San11PlatformStub
from app.san11_platform_server import create_server
from core.errors.exceptions import NotFound
from handlers import user_handler
from integrations.db import db_util
from integrations.notifications import ses
from integrations.notifications.notifier import Notifier


@pytest.mark.skipif(not os.getenv('TEST_DATABASE_URL'), reason='PostgreSQL required')
def test_ses_verification_resend_failure_and_rollback(tmp_path, monkeypatch):
    # A single connection keeps the temporary table isolated to this test.
    pool = ThreadedConnectionPool(1, 1, os.environ['TEST_DATABASE_URL'])
    monkeypatch.setattr(db_util, '_pgpool', pool)
    with db_util.connection() as conn, conn.cursor() as cursor:
        cursor.execute('CREATE TEMP TABLE verification_codes (email text PRIMARY KEY, code text NOT NULL)')
    path = tmp_path / 'ses.json'
    address = 'player@example.org'
    path.write_text(json.dumps(dict(mode='test', test_recipients=[address],
                                    region='ap-southeast-1', access_key_id='test',
                                    secret_access_key='dummy')))
    monkeypatch.setenv('STAGE', 'PROD')
    monkeypatch.setenv('NOTIFIER_SES_CONFIG_FILE', str(path))
    monkeypatch.setenv('NOTIFIER_SERVICE_ACCOUNT_FILE', '/test/gmail.json')
    monkeypatch.setattr(user_handler, 'get_user_by_email', Mock(side_effect=NotFound()))
    gmail = Mock()
    gmail_send = gmail.users().messages().send
    gmail_send.return_value.execute.return_value = {'id': 'google'}
    monkeypatch.setattr(Notifier, '_gmail_login', lambda self: gmail)
    client = Mock()
    client.send_raw_email.return_value = {'MessageId': 'ses'}
    monkeypatch.setattr(ses, '_client', Mock(return_value=client))
    server = create_server(max_workers=1)
    port = server.add_insecure_port('127.0.0.1:0')
    server.start()
    try:
        with grpc.insecure_channel(f'127.0.0.1:{port}') as channel:
            stub = San11PlatformStub(channel)

            def send():
                stub.SendVerificationCode(pb.SendVerificationCodeRequest(email=address), timeout=5)
                data = client.send_raw_email.call_args.kwargs['RawMessage']['Data']
                mail = message_from_bytes(data, policy=policy.default)
                assert mail['Subject'] == '账号验证码'
                code = mail.get_body(('plain',)).get_content().splitlines()[0]
                assert code and code in mail.get_body(('html',)).get_content()
                return code

            def verify(code):
                return stub.VerifyEmail(pb.VerifyEmailRequest(
                    email=address, verification_code=code), timeout=5).ok

            first = send()
            assert verify(first)
            second = send()
            assert verify(second) and not verify(first)
            client.send_raw_email.side_effect = TimeoutError('provider unavailable')
            with pytest.raises(grpc.RpcError) as error:
                send()
            assert error.value.code() == grpc.StatusCode.FAILED_PRECONDITION
            assert 'provider unavailable' not in error.value.details()
            gmail_send.assert_not_called()
            path.unlink()
            stub.SendVerificationCode(pb.SendVerificationCodeRequest(email=address), timeout=5)
            gmail_send.assert_called_once()
            assert client.send_raw_email.call_count == 3
    finally:
        server.stop(0).wait()
        pool.closeall()
