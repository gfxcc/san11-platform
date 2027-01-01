"""Public directory and authenticated profile boundaries (no database or live RPCs)."""
import unittest
from unittest import mock

from app.handler_context import HandlerContext
from app.protos import san11_platform_pb2 as pb
from app.san11_platform_servicer import San11PlatformServicer
from core.errors.exceptions import InvalidArgument, PermissionDenied, Unauthenticated
from handlers.user_handler import UserHandler
from models.model_user import ModelUser, default_user_settings


class UserPrivacyTest(unittest.TestCase):
    def setUp(self):
        self.user = ModelUser.from_pb(pb.User(
            name='users/12', username='Player', type=pb.User.ADMIN,
            image_url='avatar.jpeg', email='private@example.org', subscriber_count=5))
        self.user.settings = default_user_settings()
        self.user.hashed_password = 'not-for-output'
        self.repository = mock.Mock()
        self.repository.get.return_value = self.user
        self.repository.list.return_value = ([self.user], 'next')
        self.repository.update_fields.side_effect = lambda user, *args, **kwargs: user
        self.service = San11PlatformServicer(mock.Mock())
        self.service.user_handler = UserHandler(self.repository, mock.Mock())
        self.transport = mock.Mock()
        self.transport.invocation_metadata.return_value = []
        self.owner = HandlerContext(self.user, 'web', self.transport)
        self.guest = HandlerContext(None, 'web', None)

    def call(self, name, request, context):
        # Test the RPC implementation (including IAM), before error-to-gRPC conversion.
        return getattr(San11PlatformServicer, name).__wrapped__(self.service, request, context)

    def assert_public(self, response):
        self.assertEqual(response.name, self.user.name)
        self.assertEqual(response.user_id, self.user.user_id)
        self.assertEqual(response.username, self.user.username)
        self.assertEqual(response.image_url, self.user.image_url)
        self.assertEqual(response.subscriber_count, 5)
        self.assertFalse(response.email)
        self.assertFalse(response.HasField('settings'))
        self.assertEqual(response.type, pb.User.USER_TYPE_UNSPECIFIED)

    def test_get_user_only_owner_sees_private_fields(self):
        request = pb.GetUserRequest(name=self.user.name)
        other = ModelUser.from_pb(pb.User(name='users/13', type=pb.User.ADMIN))
        self.assert_public(self.call('GetUser', request, self.guest))
        self.assert_public(self.call('GetUser', request, HandlerContext(other, 'web', self.transport)))
        owner_view = self.call('GetUser', request, self.owner)
        self.assertEqual(owner_view.email, self.user.email)
        self.assertEqual(owner_view.type, pb.User.ADMIN)
        self.assertTrue(owner_view.settings.notification.send_emails)

    def test_mentions_and_directory_are_always_public(self):
        for term in ('', 'username = "Player"', 'username = "*lay*"'):
            response = self.call('ListUsers', pb.ListUsersRequest(filter=term), self.owner)
            self.assertEqual(response.next_page_token, 'next')
            self.assert_public(response.users[0])

    def test_private_directory_filters_and_sorts_rejected_before_storage(self):
        for options in ({'filter': 'email = "private@example.org"'},
                        {'filter': 'username = "Player" AND type = 1'},
                        {'order_by': 'create_time DESC, email'},
                        {'order_by': 'hashed_password'}):
            with self.subTest(options=options), self.assertRaises(InvalidArgument):
                self.call('ListUsers', pb.ListUsersRequest(**options), self.guest)
        self.repository.list.assert_not_called()

    def test_update_checks_subject_and_editable_fields(self):
        for name, uid, path in [
            ('users/13', 12, 'username'), ('users/12', 13, 'username'),
            ('users/12', 12, 'type'), ('users/12', 12, 'hashed_password'),
            ('users/12', 12, 'image_url'), ('users/12', 12, 'subscriber_count'),
        ]:
            request = pb.UpdateUserRequest(user=pb.User(name=name, user_id=uid),
                                           update_mask=pb.FieldMask(paths=[path]))
            with self.subTest(name=name, uid=uid, path=path), self.assertRaises(PermissionDenied):
                self.call('UpdateUser', request, self.owner)
        self.repository.get.assert_not_called()
        self.repository.update_fields.assert_not_called()

    def test_update_settings_writes_only_settings(self):
        request = pb.UpdateUserRequest(user=self.user.to_pb(),
                                       update_mask=pb.FieldMask(paths=['settings']))
        request.user.settings.notification.send_emails = False
        request.user.type = pb.User.REGULAR
        with self.assertRaises(Unauthenticated):
            self.call('UpdateUser', request, self.guest)
        updated = self.call('UpdateUser', request, self.owner)
        self.assertFalse(updated.settings.notification.send_emails)
        self.assertEqual(updated.type, pb.User.ADMIN)
        self.assertEqual(self.repository.update_fields.call_args.args[1], {'settings'})

    @mock.patch('handlers.user_handler.validate_email')
    @mock.patch('app.san11_platform_servicer.verify_code')
    def test_email_update_consumes_proof_for_the_new_address(self, verify, validate):
        request = pb.UpdateUserRequest(user=self.user.to_pb(),
                                       update_mask=pb.FieldMask(paths=['email']))
        request.user.email = 'new@example.org'
        with self.assertRaises(Unauthenticated):
            self.call('UpdateUser', request, self.owner)
        self.transport.invocation_metadata.return_value = [('x-san11-verification', 'code')]
        verify.return_value = False
        with self.assertRaises(Unauthenticated):
            self.call('UpdateUser', request, self.owner)
        self.repository.update_fields.assert_not_called()
        verify.return_value = True
        updated = self.call('UpdateUser', request, self.owner)
        verify.assert_called_with('new@example.org', 'code', consume=True)
        self.assertEqual(updated.email, 'new@example.org')

    @mock.patch('app.san11_platform_servicer.hash_password', return_value='password-digest')
    @mock.patch('app.san11_platform_servicer.verify_code', return_value=True)
    def test_registration_only_takes_username_email_and_password(self, verify, hash_password):
        request = pb.CreateUserRequest(user=self.user.to_pb(), password='password',
                                       verification_code='code')
        handler = self.service.user_handler = mock.Mock()
        handler.create_user.return_value = (self.user, mock.Mock(sid='session'))
        self.call('CreateUser', request, self.guest)
        verify.assert_called_once_with(self.user.email, 'code', consume=True)
        _, created_user, _ = handler.create_user.call_args.args
        self.assertEqual(created_user.type, pb.User.REGULAR)
        self.assertFalse(created_user.name)
        self.assertFalse(created_user.subscriber_count)
        self.assertEqual(created_user.hashed_password, 'password-digest')
        self.assertEqual(created_user.email, self.user.email)


if __name__ == '__main__':
    unittest.main()
