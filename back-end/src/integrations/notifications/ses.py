"""Opt-in SES transport. The optional file is shared by the API and worker."""
import json
import logging
import os
import re
from email.mime.multipart import MIMEMultipart
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from core.errors.exceptions import FailedPrecondition

logger = logging.getLogger(__name__)
SENDER = 'no-reply@san11pk.org'


@lru_cache(maxsize=1)
def _client(region, access_key_id, secret_access_key):
    # One client per process. Never fall through to the S3 or instance identity.
    return boto3.session.Session().client(
        'ses', region_name=region, aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
        config=Config(connect_timeout=3, read_timeout=5,
                      retries={'total_max_attempts': 1}))


def _route(recipient: str, notification: bool):
    # Re-read on each delivery so removing the file rolls both processes back
    # without a deploy. Only explicit modes can broaden the test audience.
    path = os.environ.get('NOTIFIER_SES_CONFIG_FILE')
    if not path:
        return None
    try:
        with open(path, encoding='utf-8') as stream:
            config = json.load(stream)
        if not isinstance(config, dict):
            raise ValueError
        mode = config['mode']
        if mode == 'test':
            addresses = config['test_recipients']
            if not isinstance(addresses, list) or not all(
                    isinstance(address, str) for address in addresses):
                raise ValueError
            if recipient.lower() not in {a.lower() for a in addresses}:
                return None
        elif mode == 'notifications':
            if not notification:
                return None
        elif mode != 'all':
            raise ValueError
        for key in ('region', 'access_key_id', 'secret_access_key'):
            if not isinstance(config[key], str) or not config[key].strip():
                raise ValueError
        if not re.fullmatch(r'[a-z]{2}-[a-z]+-\d+', config['region']):
            raise ValueError
        return config
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError):
        logger.error('Cannot read valid SES configuration, keeping Gmail')
        return None


def try_send(message: MIMEMultipart, *, notification: bool) -> bool:
    """False selects Gmail. Never retry an attempted SES send via another API."""
    recipient = message.get('To', '')
    config = _route(recipient, notification)
    if config is None:
        return False
    try:
        if (not re.fullmatch(r'[^\s,;<>@]+@[^\s,;<>@]+', recipient)
                or len(message.get_all('To')) != 1
                or message.get('From') != SENDER or message['Cc'] or message['Bcc']):
            raise ValueError
        client = _client(config['region'], config['access_key_id'],
                         config['secret_access_key'])
        # Keep the MIME builder's encoding policy for Chinese headers on
        # Python 3.8/3.9, changing only the line endings to SMTP CRLF.
        mime = message.as_bytes(policy=message.policy.clone(linesep='\r\n'))
        result = client.send_raw_email(
            Source=SENDER, Destinations=[recipient],
            RawMessage={'Data': mime})
        logger.info('SES accepted email mode=%s id=%s', config['mode'], result['MessageId'])
    except Exception as exc:
        # AWS exceptions may contain a recipient or request data. A timeout
        # can also mean that SES accepted the message but the response was lost.
        reason = type(exc).__name__
        if isinstance(exc, ClientError):
            reason = exc.response.get('Error', {}).get('Code', reason)
        logger.error('SES delivery unconfirmed mode=%s error=%s', config['mode'], reason)
        if not notification:
            raise FailedPrecondition('暂时无法确认邮件发送结果，请稍后重试') from None
        # A failed optional email must not interrupt the next subscriber.
    return True
