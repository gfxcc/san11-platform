import json
import os
import boto3
import unittest
from email import message_from_bytes, policy
from unittest.mock import Mock, patch

from botocore.exceptions import ClientError, ReadTimeoutError
from botocore.stub import ANY, Stubber

from core.errors.exceptions import FailedPrecondition
from integrations.notifications import mail_config, ses
from integrations.notifications.mail_config import Kind
from integrations.notifications.notifier import Notifier, create_message, notify


class SesTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {
            'STAGE': 'PROD', 'NOTIFIER_USE_SES_ROLE': '1',
            'AWS_EC2_METADATA_DISABLED': 'true',
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.ssm = Mock()
        self.write(mode='test', test_recipients=['test@example.org'])
        self.enter_patch(patch.object(ses, 'delivery', mail_config.Delivery()))
        self.clock = self.enter_patch(patch.object(mail_config, 'time'))
        self.clock.monotonic.return_value = 100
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
        self.factory = self.enter_patch(patch.object(
            mail_config, '_clients', return_value=(self.ssm, self.client)))

    def enter_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def write(self, **options):
        options.setdefault('mode', 'test')
        self.ssm.get_parameter.return_value = {'Parameter': {'Value': json.dumps(options)}}

    @patch('builtins.print')
    def test_preflight_reads_without_sending_or_printing_addresses(self, output):
        mail_config.check()
        output.assert_called_once_with('Mail configuration loaded, mode=test')
        self.client.send_raw_email.assert_not_called()
        self.login.assert_not_called()
        self.ssm.get_parameter.side_effect = RuntimeError('unavailable')
        with self.assertLogs(mail_config.logger, level='ERROR'), self.assertRaises(SystemExit):
            mail_config.check()

    def test_disabled_without_explicit_opt_in(self):
        del os.environ['NOTIFIER_USE_SES_ROLE']
        self.notifier.send_email(self.message)
        self.factory.assert_not_called()
        self.gmail_send.assert_called_once()

    def test_live_switch_rollback_and_session_refresh(self):
        self.write(mode='gmail')
        self.notifier.send_email(self.message)
        self.write(mode='all')
        self.notifier.send_email(self.message)
        self.ssm.get_parameter.assert_called_once_with(Name=mail_config.PARAMETER)
        self.clock.monotonic.return_value += 31
        self.notifier.send_email(self.message)
        self.factory.assert_called_once()
        self.write(mode='gmail')
        self.clock.monotonic.return_value += 3100
        self.notifier.send_email(self.message)
        self.assertEqual(self.factory.call_count, 2)
        self.client.send_raw_email.assert_called_once()
        self.assertEqual(self.gmail_send.call_count, 3)

    def test_invalid_config_does_not_enable_ses_or_leak_values(self):
        for value in ['{', 'null', '{}', '{"mode":"all","test_recipients":[]}',
                      '{"mode":"typo"}', '{"mode":"test","test_recipients":"dummy"}',
                      '{"mode":"test","test_recipients":[]}']:
            self.clock.monotonic.return_value += 31
            self.ssm.get_parameter.return_value = {'Parameter': {'Value': value}}
            with self.assertLogs(mail_config.logger, level='ERROR') as logs:
                self.notifier.send_email(self.message)
            self.assertNotIn('dummy', str(logs.output))
        self.client.send_raw_email.assert_not_called()
        self.assertEqual(self.gmail_send.call_count, 7)

    def test_pre_send_failure_keeps_gmail_and_recovers(self):
        self.factory.side_effect = RuntimeError('sensitive')
        with self.assertLogs(mail_config.logger, level='ERROR') as logs:
            self.notifier.send_email(self.message)
        self.assertNotIn('sensitive', str(logs.output))
        self.factory.side_effect = None
        self.clock.monotonic.return_value += 31
        self.notifier.send_email(self.message)
        self.gmail_send.assert_called_once()
        self.client.send_raw_email.assert_called_once()

    def test_verification_only_does_not_route_other_messages(self):
        self.write(mode='verification')
        self.notifier.send_email(self.message)
        self.notifier.send_email(self.message, kind=Kind.NOTIFICATION)
        self.client.send_raw_email.assert_not_called()
        self.notifier.send_email(self.message, kind=Kind.VERIFICATION)
        self.client.send_raw_email.assert_called_once()
        self.assertEqual(self.gmail_send.call_count, 2)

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
        self.notifier.send_email(self.message, kind=Kind.NOTIFICATION)
        self.client.send_raw_email.assert_called_once()
        self.gmail_send.assert_called_once()

    def test_notification_mode_never_routes_verification_to_ses(self):
        self.write(mode='notifications')
        self.notifier.send_email(self.message, kind=Kind.VERIFICATION)
        self.gmail_send.assert_called_once()
        self.client.send_raw_email.assert_not_called()
        self.notifier.send_email(self.message, kind=Kind.NOTIFICATION)
        self.client.send_raw_email.assert_called_once()

    def test_ses_without_gmail_preserves_mime(self):
        self.write(mode='all')
        Notifier().send_email(self.message)
        self.login.assert_not_called()
        self.factory.assert_called_once()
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
        self.client.send_raw_email.assert_not_called()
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
        client = boto3.session.Session().client(
            'ses', region_name=mail_config.REGION, aws_access_key_id='test',
            aws_secret_access_key='dummy', config=mail_config.AWS_CONFIG)
        self.assertEqual(client.meta.config.retries['total_max_attempts'], 1)
        self.assertLessEqual(client.meta.config.read_timeout, 5)
        with Stubber(client) as stub, patch.object(
                ses.delivery, 'route', return_value=('test', client)):
            stub.add_response('send_raw_email', {'MessageId': 'ok'}, {
                'Source': ses.SENDER, 'Destinations': ['test@example.org'],
                'RawMessage': {'Data': ANY}})
            message = create_message('test@example.org', None, '主题', '内容', None)
            self.assertTrue(ses.try_send(message, kind=Kind.OTHER))
            stub.assert_no_pending_responses()

    @patch.object(mail_config, 'get_aws_credentials')
    @patch.object(boto3.session, 'Session')
    def test_only_temporary_credentials_are_used_for_mail(self, session, credentials):
        base, temporary = Mock(), Mock()
        session.side_effect = [base, temporary]
        sts = base.client.return_value
        sts.get_caller_identity.return_value = {
            'Account': '123456789012',
            'Arn': 'arn:aws:iam::123456789012:user/san11-platform-backend'}
        sts.assume_role.return_value = {'Credentials': {
            'AccessKeyId': 'temp', 'SecretAccessKey': 'tempsecret', 'SessionToken': 'session'}}
        mail_config._clients()
        sts.assume_role.assert_called_once_with(
            RoleArn='arn:aws:iam::123456789012:role/san11pk-mailer',
            RoleSessionName='san11pk-notifier', DurationSeconds=3600)
        session.assert_called_with(region_name='ap-southeast-1', aws_access_key_id='temp',
                                   aws_secret_access_key='tempsecret', aws_session_token='session')
        self.assertEqual([c.args[0] for c in temporary.client.call_args_list], ['ssm', 'ses'])

    @patch.object(mail_config, 'get_aws_credentials')
    @patch.object(boto3.session, 'Session')
    def test_unexpected_source_identity_cannot_assume_role(self, session, credentials):
        sts = session.return_value.client.return_value
        sts.get_caller_identity.return_value = {'Account': '123456789012', 'Arn': 'unexpected'}
        with self.assertRaises(ValueError):
            mail_config._clients()
        sts.assume_role.assert_not_called()
