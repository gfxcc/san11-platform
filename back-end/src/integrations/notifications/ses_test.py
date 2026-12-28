import json
import os
import tempfile
import unittest
from email import message_from_bytes, policy
from pathlib import Path
from unittest.mock import Mock, patch

from botocore.exceptions import ClientError, ReadTimeoutError
from botocore.stub import ANY, Stubber

from core.errors.exceptions import FailedPrecondition
from integrations.notifications import ses
from integrations.notifications.notifier import Notifier, create_message, notify


class SesTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'ses.json'
        env = patch.dict(os.environ, {
            'STAGE': 'PROD', 'NOTIFIER_SES_CONFIG_FILE': str(self.path),
            'AWS_EC2_METADATA_DISABLED': 'true',
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.config = dict(region='ap-southeast-1', access_key_id='test',
                           secret_access_key='dummy', mode='test',
                           test_recipients=['test@example.org'])
        self.write()
        self.message = create_message('test@example.org', None, '账号验证码',
                                      '测试内容', None)
        self.gmail = Mock()
        login = patch.object(Notifier, '_gmail_login', return_value=self.gmail)
        self.login = login.start()
        self.addCleanup(login.stop)
        self.gmail_send = self.gmail.users().messages().send
        self.gmail_send.return_value.execute.return_value = {'id': 'gmail'}
        self.notifier = Notifier('/test/gmail.json')
        self.client = Mock()
        self.client.send_raw_email.return_value = {'MessageId': 'ses-id'}
        factory = patch.object(ses, '_client', return_value=self.client)
        self.factory = factory.start()
        self.addCleanup(factory.stop)

    def write(self, **changes):
        self.config.update(changes)
        self.path.write_text(json.dumps(self.config))

    def test_missing_file_and_live_rollback(self):
        self.path.unlink()
        self.notifier.send_email(self.message)
        self.factory.assert_not_called()
        self.write(mode='all')
        self.notifier.send_email(self.message)
        self.path.unlink()
        self.notifier.send_email(self.message)
        self.client.send_raw_email.assert_called_once()
        self.assertEqual(self.gmail_send.call_count, 2)

    def test_invalid_config_does_not_enable_ses_or_leak_values(self):
        for value in ['{', 'null', '{}', '{"mode":"all"}',
                      json.dumps(dict(self.config, mode='typo')),
                      json.dumps(dict(self.config, test_recipients='test@example.org')),
                      json.dumps(dict(self.config, secret_access_key=''))]:
            self.path.write_text(value)
            with self.assertLogs(ses.logger, level='ERROR') as logs:
                self.notifier.send_email(self.message)
            self.assertNotIn('dummy', str(logs.output))
        self.factory.assert_not_called()
        self.assertEqual(self.gmail_send.call_count, 7)

    def test_no_cross_environment_send(self):
        for stage in ('DEV', 'STAGING', 'AUTOPUSH'):
            with patch.dict(os.environ, STAGE=stage):
                Notifier().send_email(self.message)
        self.factory.assert_not_called()
        self.login.assert_not_called()

    def test_test_mode_exact_recipient_only(self):
        self.write(test_recipients=['TEST@example.org'])
        self.notifier.send_email(self.message)
        self.message.replace_header('To', 'other-test@example.org')
        self.notifier.send_email(self.message, notification=True)
        self.client.send_raw_email.assert_called_once()
        self.gmail_send.assert_called_once()

    def test_notification_mode_never_routes_verification_to_ses(self):
        self.write(mode='notifications')
        self.notifier.send_email(self.message)
        self.gmail_send.assert_called_once()
        self.factory.assert_not_called()
        self.notifier.send_email(self.message, notification=True)
        self.client.send_raw_email.assert_called_once()

    def test_ses_without_gmail_preserves_mime(self):
        self.write(mode='all')
        Notifier().send_email(self.message)
        self.login.assert_not_called()
        self.factory.assert_called_once_with('ap-southeast-1', 'test', 'dummy')
        args = self.client.send_raw_email.call_args.kwargs
        self.assertEqual(args['Source'], 'no-reply@san11pk.org')
        self.assertEqual(args['Destinations'], ['test@example.org'])
        message = message_from_bytes(args['RawMessage']['Data'], policy=policy.default)
        self.assertEqual(message['Subject'], '账号验证码')
        self.assertEqual(message['From'], args['Source'])
        self.assertIn('https://san11pk.org/settings/notifications', message['List-Unsubscribe'])
        for subtype in ('plain', 'html'):
            self.assertIn('测试内容', message.get_body((subtype,)).get_content())

    def test_timeout_or_rejection_never_duplicates_verification(self):
        for exc in (ReadTimeoutError(endpoint_url='https://example.org'),
                    ClientError({'Error': {'Code': 'MessageRejected',
                                           'Message': 'test@example.org dummy'}},
                                'SendRawEmail')):
            self.client.send_raw_email.side_effect = exc
            with self.assertLogs(ses.logger, level='ERROR') as logs:
                with self.assertRaises(FailedPrecondition):
                    self.notifier.send_email(self.message)
            self.assertNotIn('test@example.org', str(logs.output))
            self.assertNotIn('dummy', str(logs.output))
        self.assertEqual(self.client.send_raw_email.call_count, 2)
        self.login.assert_not_called()

    def test_reject_multiple_destinations_and_wrong_sender(self):
        self.write(mode='all')
        for key, value in [('To', 'a@example.org,b@example.org'),
                           ('From', 'other@example.org'), ('Bcc', 'other@example.org')]:
            msg = create_message('test@example.org', None, 'subject', 'body', None)
            del msg[key]
            msg[key] = value
            with self.assertLogs(ses.logger, level='ERROR'), self.assertRaises(FailedPrecondition):
                self.notifier.send_email(msg)
        self.factory.assert_not_called()
        self.login.assert_not_called()

    @patch('integrations.notifications.notifier._send_notification')
    def test_failed_optional_email_does_not_block_site_or_next_recipient(self, in_app):
        self.write(mode='notifications')
        self.client.send_raw_email.side_effect = [ValueError(), {'MessageId': 'ok'}]
        actor = Mock(user_id=1, username='作者')
        actor.get_avatar_url.return_value = 'https://example.org/avatar'
        for i in range(3):
            receiver = Mock(user_id=i + 2, email=f'user{i}@example.org')
            receiver.settings.notification.send_emails = i != 1
            notify(actor, receiver, '有人回复了你的帖子', 'threads/123', '')
        self.assertEqual(in_app.call_count, 3)
        self.assertEqual(self.client.send_raw_email.call_count, 2)
        self.login.assert_not_called()


class SesSdkTest(unittest.TestCase):
    def test_botocore_contract_and_no_retries(self):
        self.addCleanup(ses._client.cache_clear)
        client = ses._client('ap-southeast-1', 'test', 'dummy')
        self.assertEqual(client.meta.config.retries['total_max_attempts'], 1)
        self.assertLessEqual(client.meta.config.read_timeout, 5)
        with Stubber(client) as stub, patch.object(ses, '_route', return_value={
                'mode': 'test', 'region': 'ap-southeast-1',
                'access_key_id': 'test', 'secret_access_key': 'dummy'}):
            stub.add_response('send_raw_email', {'MessageId': 'ok'}, {
                'Source': ses.SENDER, 'Destinations': ['test@example.org'],
                'RawMessage': {'Data': ANY}})
            message = create_message('test@example.org', None, '主题', '内容', None)
            self.assertTrue(ses.try_send(message, notification=False))
            stub.assert_no_pending_responses()
