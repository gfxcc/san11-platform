"""Best-effort daily aggregates for link issuance, never a billing ledger."""
import logging
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from threading import Thread

LOGGER = logging.getLogger(__name__)
BEIJING = timezone(timedelta(hours=8))
GIB = 1024 ** 3

_SCHEMA = """CREATE TABLE IF NOT EXISTS download_days(
    day TEXT PRIMARY KEY, web INTEGER DEFAULT 0, gateway INTEGER DEFAULT 0,
    other INTEGER DEFAULT 0, bytes INTEGER DEFAULT 0, external INTEGER DEFAULT 0,
    estimated INTEGER DEFAULT 0, unknown INTEGER DEFAULT 0, alert INTEGER DEFAULT 0
)"""


def _size(binary):
    if not binary.file:
        return 0, 1, 0, 0
    if getattr(binary, 'size_bytes', 0):
        return binary.size_bytes, 0, 0, 0
    # Older rows only have a rounded display label.
    match = re.fullmatch(r'(\d{1,9}(?:\.\d{1,4})?)\s*(BYTE|KB|MB|GB)', (binary.size or '').upper())
    if match:
        amount = round(float(match[1]) * {'BYTE': 1, 'KB': 1024, 'MB': 1024 ** 2, 'GB': GIB}[match[2]])
        if 0 < amount <= 1024 * GIB:
            return amount, 0, 1, 0
    return 0, 0, 0, 1


def _record(path, today, source, binary):
    day = today.isoformat()
    with closing(sqlite3.connect(path, timeout=0.05)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute(_SCHEMA)
        db.execute('INSERT OR IGNORE INTO download_days(day) VALUES(?)', (day,))
        db.execute('''UPDATE download_days SET web=web+?, gateway=gateway+?, other=other+?,
                   bytes=bytes+?, external=external+?, estimated=estimated+?, unknown=unknown+?
                   WHERE day=?''', (source == 'web', source == 'gateway', source not in ('web', 'gateway'),
                                    *_size(binary), day))
        db.execute('DELETE FROM download_days WHERE day<?', ((today - timedelta(days=29)).isoformat(),))
        total, alerted = db.execute('SELECT bytes,alert FROM download_days WHERE day=?', (day,)).fetchone()
        if alerted or total < GIB:
            return
        days, average = db.execute(
            'SELECT count(*),avg(bytes) FROM download_days WHERE day>=? AND day<?',
            ((today - timedelta(days=7)).isoformat(), day)).fetchone()
        if total >= 10 * GIB or (days >= 3 and total > 3 * average):
            db.execute('UPDATE download_days SET alert=1 WHERE day=?', (day,))
            return total


def _notify(total):
    try:
        from integrations.notifications.notifier import _send_notification
        from models.model_user import get_admins
        text = f'下载量提醒 · 今日已发放约 {total / GIB:.2f} GiB 的站内文件链接，点击查看来源和费用估算。'
        for admin in get_admins():
            try:
                # In-app only. Never trigger email delivery from public traffic.
                _send_notification(admin.user_id, admin.user_id, text, 'admin-message-board?panel=traffic', '')
            except Exception:
                LOGGER.warning('Download notification unavailable')
    except Exception:
        LOGGER.warning('Download alert dispatcher unavailable')


def record_download(binary, source):
    path = os.getenv('DOWNLOAD_DB')
    if not path:
        return
    try:
        total = _record(path, datetime.now(BEIJING).date(), source, binary)
        if total:
            Thread(target=_notify, args=(total,), daemon=True).start()
    except Exception:
        # The download still succeeds if the aggregate store is unavailable.
        LOGGER.warning('Download metrics unavailable')
