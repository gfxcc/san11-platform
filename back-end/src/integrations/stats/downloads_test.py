import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.handler_context import HandlerContext
from app.protos import san11_platform_pb2 as pb
from integrations.stats import downloads as d
from models.model_binary import ModelBinary


class DownloadMetricsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = os.path.join(tmp.name, 'daily.db')
        self.today = date(2027, 1, 1)
        self.binary = SimpleNamespace(file=True, size_bytes=d.GIB, size='7 MB')

    def read(self):
        with closing(sqlite3.connect(self.file)) as db:
            return db.execute('SELECT * FROM download_days ORDER BY day').fetchall()

    def test_channel_for_anonymous_traffic(self):
        for meta, expected in [([], 'other'), ([('client', 'web')], 'other'),
                               ([('x-san11-transport', 'gateway')], 'gateway'),
                               ([('x-san11-web-peer', '192.0.2.1')], 'web')]:
            ctx = Mock()
            ctx.invocation_metadata.return_value = meta
            self.assertEqual(HandlerContext.from_service_context(ctx).source, expected)

    def test_exact_bytes_internal_only(self):
        binary = ModelBinary.from_pb(pb.Binary(description='notes', size='1 KB'))
        binary.size_bytes = 1050
        row = binary.to_db()
        for key in ("create_time", "update_time"):
            row[key] = "2027-01-01T00:00:00+00:00"
        self.assertEqual(ModelBinary.from_db(row).size_bytes, 1050)
        self.assertNotIn('size_bytes', binary.to_pb().DESCRIPTOR.fields_by_name)
        del row['size_bytes']
        self.assertEqual(ModelBinary.from_db(row).size_bytes, 0)

    def test_cost_basis_and_sources(self):
        d._record(self.file, self.today, 'web', self.binary)
        for size in ['1.50 MB', 'missing']:
            d._record(self.file, self.today, 'gateway', SimpleNamespace(file=True, size=size))
        d._record(self.file, self.today, 'other', SimpleNamespace(file=None))
        self.assertEqual(self.read(), [('2027-01-01', 1, 2, 1, d.GIB+1572864, 1, 1, 1, 0)])

    def test_thresholds_retention_and_one_alert_per_day(self):
        for days in (30, 3, 2, 1):
            d._record(self.file, self.today - timedelta(days=days), 'web', self.binary)
        for i in range(1, 6):
            result = d._record(self.file, self.today, 'gateway', self.binary)
            self.assertEqual(result, 4*d.GIB if i == 4 else None)
        self.assertEqual(len(self.read()), 4)
        self.binary.size_bytes = 10*d.GIB
        self.assertEqual(d._record(self.file, self.today + timedelta(days=10), 'web', self.binary), 10*d.GIB)

    @patch('integrations.notifications.notifier._send_notification')
    @patch('models.model_user.get_admins')
    def test_only_in_app_admin_notification(self, admins, send):
        admins.return_value = [SimpleNamespace(user_id=7)]
        d._notify(d.GIB)
        send.assert_called_once()
        self.assertEqual(send.call_args[0][:2], (7, 7))
        self.assertIn('panel=traffic', send.call_args[0][3])

    def test_storage_failure_does_not_break_download(self):
        with patch.dict(os.environ, DOWNLOAD_DB=self.file+'/missing'), self.assertLogs(d.LOGGER):
            d.record_download(self.binary, 'gateway')
