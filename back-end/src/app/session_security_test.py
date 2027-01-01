import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.grpc_adapter import grpc_abort_on_exception
from app.handler_context import HandlerContext
from app.protos import san11_platform_pb2 as pb
from app.san11_platform_servicer import San11PlatformServicer
from core.auth.session import Session
from core.errors.exceptions import InvalidArgument, NotFound, Unauthenticated
from handlers import user_handler


class SessionSecurityTest(unittest.TestCase):
    @patch('handlers.user_handler.generate_verification_code')
    def test_verification_has_one_recipient(self, generate):
        handler = user_handler.UserHandler(Mock(), Mock())
        for email in ('', 'no-domain', 'a@example.org,b@example.org', 'a@example.org\n'):
            with self.assertRaises(InvalidArgument):
                handler.send_verification_code(email, None)
        generate.assert_not_called()

    def test_errors_log_neither_inputs_nor_exception_messages(self):
        context = Mock()
        context.invocation_metadata.return_value = [('sid', 'session-secret'),
                                                    ('x-san11-verification', 'mail-code')]
        for error in [Unauthenticated('private-error'), ValueError('private-error')]:
            @grpc_abort_on_exception
            def submit(_, request, handler_context):
                raise error
            with patch.object(HandlerContext, 'from_service_context'), \
                    self.assertLogs('grpc_adapter.py', level='DEBUG') as logs:
                submit(None, 'private-password', context)
            output = ' '.join(logs.output)
            self.assertIn('submit', output)
            for secret in ('session-secret', 'mail-code', 'private-password', 'private-error'):
                self.assertNotIn(secret, output)

    def test_session_expiration_does_not_load_user_or_reissue_id(self):
        with patch('core.auth.session.run_sql_with_param_and_fetch_one') as fetch, \
                patch('core.auth.session.repository_for') as repo:
            fetch.return_value = None
            with self.assertRaises(NotFound) as error:
                Session.from_sid('session-secret')
            self.assertNotIn('session-secret', str(error.exception))
            fetch.return_value = (1, 0)
            with self.assertRaises(Unauthenticated):
                Session.from_sid('expired')
            repo.assert_not_called()

    def test_fresh_session_per_login_and_logout_revoke_current(self):
        user = SimpleNamespace(user_id=9, hashed_password='hash')
        handler = user_handler.UserHandler(Mock(), Mock())
        with patch('handlers.user_handler.verify_password', return_value=True), \
                patch('core.auth.session.run_sql_with_param'), \
                patch('core.auth.session.repository_for'):
            first = handler.sign_in(user, 'test', None)[1]
            second = handler.sign_in(user, 'test', None)[1]
            self.assertNotEqual(first, second)
            self.assertEqual(uuid.UUID(first).version, 4)
        session = Mock(user=user)
        req_context = Mock()
        req_context.invocation_metadata.return_value = [('sid', second)]
        with patch.object(Session, 'from_sid', return_value=session):
            status = San11PlatformServicer(Mock()).SignOut(pb.SignOutRequest(), req_context)
        self.assertEqual(status.code, 0)
        session.revoke.assert_called_once_with()

    def test_password_recovery_requires_code_and_revokes_sessions(self):
        user = Mock(user_id=5, email='player@example.org')
        servicer = San11PlatformServicer(Mock())
        servicer.user_repository = Mock()
        servicer.user_repository.get.return_value = user
        context = HandlerContext(None, None, None)
        request = pb.UpdatePasswordRequest(name='users/5', password='Example-Pass')
        update = San11PlatformServicer.UpdatePassword.__wrapped__
        with self.assertRaises(Unauthenticated):
            update(servicer, request, context)
        servicer.user_handler.update.assert_not_called()
        request.verification_code = 'valid'
        with patch('app.san11_platform_servicer.verify_code', return_value=True) as verify, \
                patch('app.san11_platform_servicer.hash_password', return_value='new'), \
                patch.object(Session, 'revoke_other_sessions') as revoke:
            update(servicer, request, context)
        verify.assert_called_once_with(user.email, 'valid', consume=True)
        revoke.assert_called_once_with(5, None)
        self.assertEqual(user.hashed_password, 'new')

    def test_verification_ttl_and_single_winner(self):
        address = 'PLAYER@example.org'
        with patch.object(user_handler, 'run_sql_with_param') as store, \
                patch.object(user_handler, 'run_sql_with_param_and_fetch_one') as read, \
                patch.object(user_handler, 'time') as clock:
            clock.time.return_value = 1000
            code = user_handler.generate_verification_code(address)
            saved = store.call_args.args[1]
            self.assertEqual(saved['email'], address.lower())
            self.assertNotIn(code, saved['code'])
            read.return_value = (saved['code'],)
            self.assertFalse(user_handler.verify_code(address, '0' * 36, consume=True))
            self.assertTrue(user_handler.verify_code(address, code))
            clock.time.return_value += user_handler.CODE_TTL_SECONDS
            self.assertFalse(user_handler.verify_code(address, code))
            read.return_value = (code,)
            self.assertFalse(user_handler.verify_code(address, code))
            clock.time.return_value = 1000
            read.side_effect = [(saved['code'],), (1,), (saved['code'],), None]
            self.assertTrue(user_handler.verify_code(address, code, consume=True))
            self.assertFalse(user_handler.verify_code(address, code, consume=True))
