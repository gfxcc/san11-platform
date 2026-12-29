"""Read the rollout switch under a short-lived, send-only application role."""
import json
import logging
import os
import re
import threading
import time
from enum import Enum

import boto3
from botocore.config import Config

from core.common.credentials import get_aws_credentials

logger = logging.getLogger(__name__)
REGION = 'ap-southeast-1'
PARAMETER = '/san11pk/production/mail'
ROLE = 'san11pk-mailer'
AWS_CONFIG = Config(connect_timeout=2, read_timeout=4,
                    retries={'total_max_attempts': 1})


class Kind(Enum):
    OTHER = 'other'
    VERIFICATION = 'verification'
    NOTIFICATION = 'notifications'


def _clients():
    # The host identity can assume this role but has no direct SES permissions.
    creds = get_aws_credentials()
    sts = boto3.session.Session().client(
        'sts', region_name=REGION, config=AWS_CONFIG,
        aws_access_key_id=creds.access_key_id,
        aws_secret_access_key=creds.secret_access_key)
    identity = sts.get_caller_identity()
    account = identity['Account']
    if identity['Arn'] != f'arn:aws:iam::{account}:user/san11-platform-backend':
        raise ValueError('Unexpected backend identity')
    data = sts.assume_role(RoleArn=f'arn:aws:iam::{account}:role/{ROLE}',
                           RoleSessionName='san11pk-notifier',
                           DurationSeconds=3600)['Credentials']
    session = boto3.session.Session(
        region_name=REGION, aws_access_key_id=data['AccessKeyId'],
        aws_secret_access_key=data['SecretAccessKey'],
        aws_session_token=data['SessionToken'])
    return session.client('ssm', config=AWS_CONFIG), session.client('ses', config=AWS_CONFIG)


def parse_config(value):
    config = json.loads(value)
    if not isinstance(config, dict) or config.get('mode') not in (
            'gmail', 'test', 'verification', 'notifications', 'all'):
        raise ValueError('Invalid mail mode')
    if config['mode'] == 'test':
        addresses = config.get('test_recipients')
        if not isinstance(addresses, list) or not addresses or not all(
                isinstance(address, str) and re.fullmatch(r'[^\s,;<>@]+@[^\s,;<>@]+', address)
                for address in addresses):
            raise ValueError('Invalid test recipient list')
    elif 'test_recipients' in config:
        # Refuse to widen a test by editing only the mode.
        raise ValueError('Test recipients only valid in test mode')
    return config


class Delivery:
    def __init__(self):
        self._lock = threading.Lock()
        self._config = None
        self._session = None
        self._refresh_config = self._refresh_session = 0

    def _read(self):
        with self._lock:
            now = time.monotonic()
            if now >= self._refresh_config:
                try:
                    if self._session is None or now >= self._refresh_session:
                        self._session = _clients()
                        self._refresh_session = now + 3000
                    ssm, client = self._session
                    value = ssm.get_parameter(Name=PARAMETER)['Parameter']['Value']
                    self._config = (parse_config(value), client)
                except Exception as exc:
                    # No send attempted. Do not log the parameter or credentials.
                    logger.error('Mail configuration unavailable, using Gmail (%s)',
                                 type(exc).__name__)
                    self._session = self._config = None
                self._refresh_config = time.monotonic() + 30
            return self._config

    def route(self, recipient: str, kind: Kind):
        if os.environ.get('NOTIFIER_USE_SES_ROLE') != '1':
            return None
        snapshot = self._read()
        if snapshot is None:
            return None
        config, client = snapshot
        mode = config['mode']
        if mode == 'test':
            if recipient.lower() not in {a.lower() for a in config['test_recipients']}:
                return None
        elif mode != 'all' and mode != kind.value:
            return None
        return mode, client


delivery = Delivery()


def check():
    """Read-only preflight inside either production container."""
    if os.environ.get('NOTIFIER_USE_SES_ROLE') != '1':
        raise SystemExit('Mail role disabled')
    snapshot = Delivery()._read()
    if snapshot is None:
        raise SystemExit('Mail role or parameter unavailable')
    config, _ = snapshot
    print('Mail configuration loaded, mode=' + config['mode'])


if __name__ == '__main__':
    check()
