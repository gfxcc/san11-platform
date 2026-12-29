"""Opt-in SES transport. The API and worker share a rollout parameter."""
import logging
import re
from email.mime.multipart import MIMEMultipart

from botocore.exceptions import ClientError

from core.errors.exceptions import FailedPrecondition
from integrations.notifications.mail_config import Kind, delivery

logger = logging.getLogger(__name__)
SENDER = 'no-reply@san11pk.org'


def try_send(message: MIMEMultipart, *, kind: Kind) -> bool:
    """False selects Gmail. Never retry an attempted SES send via another API."""
    recipient = message.get('To', '')
    route = delivery.route(recipient, kind)
    if route is None:
        return False
    mode, client = route
    try:
        if (not re.fullmatch(r'[^\s,;<>@]+@[^\s,;<>@]+', recipient)
                or len(message.get_all('To')) != 1
                or message.get('From') != SENDER or message['Cc'] or message['Bcc']):
            raise ValueError
        # Keep the MIME builder's encoding policy for Chinese headers on
        # Python 3.8/3.9, changing only the line endings to SMTP CRLF.
        mime = message.as_bytes(policy=message.policy.clone(linesep='\r\n'))
        result = client.send_raw_email(
            Source=SENDER, Destinations=[recipient],
            RawMessage={'Data': mime})
        logger.info('SES accepted email mode=%s id=%s', mode, result['MessageId'])
    except Exception as exc:
        # AWS exceptions may contain a recipient or request data. A timeout
        # can also mean that SES accepted the message but the response was lost.
        reason = type(exc).__name__
        if isinstance(exc, ClientError):
            reason = exc.response.get('Error', {}).get('Code', reason)
        logger.error('SES delivery unconfirmed mode=%s error=%s', mode, reason)
        if kind is not Kind.NOTIFICATION:
            raise FailedPrecondition('暂时无法确认邮件发送结果，请稍后重试') from None
        # A failed optional email must not interrupt the next subscriber.
    return True
