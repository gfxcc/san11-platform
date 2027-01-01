import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from app.request_limits import RequestLimits, CATALOG_READS, REVIEW
from core.errors.exceptions import PermissionDenied, ResourceExhausted


class LimitsTest(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.limits = RequestLimits(clock=lambda: self.now, max_entries=64)
        self.peer = {'x-san11-web-peer': '192.0.2.5', 'origin': 'https://san11pk.org'}

    def test_rest_clients_keep_their_independent_public_contract(self):
        for _ in range(1000):
            for method in ('ListPackages', 'ListBinaries', 'DownloadBinary'):
                self.limits.check(method, None, {'client': 'tool'})
        self.assertFalse(self.limits._buckets)

    def test_web_downloads_recover_without_blocking_readers(self):
        for _ in range(60):
            self.limits.check('DownloadBinary', None, self.peer)
        with self.assertRaises(ResourceExhausted):
            self.limits.check('DownloadBinary', None, self.peer)
        self.limits.check('ListPackages', None, self.peer)
        self.limits.check('DownloadBinary', None, {'x-san11-web-peer': '192.0.2.7'})
        self.now += 1
        self.limits.check('DownloadBinary', None, self.peer)

    def test_mail_cooldown_shared_across_clients_and_recovers(self):
        for _ in range(6):
            self.limits.check('SendVerificationCode', SimpleNamespace(email='TEST@example.org'), self.peer)
            with self.assertRaises(ResourceExhausted):
                self.limits.check('SendVerificationCode', SimpleNamespace(email='test@example.org'), {})
            self.now += 60
        with self.assertRaises(ResourceExhausted):
            self.limits.check('SendVerificationCode', SimpleNamespace(email='test@example.org'), self.peer)
        self.now += 600
        self.limits.check('SendVerificationCode', SimpleNamespace(email='test@example.org'), self.peer)
        self.assertNotIn('example.org', str(self.limits._buckets))

    def test_review_allows_only_guest_catalog(self):
        for rpc in CATALOG_READS:
            self.limits.check(rpc, None, {'origin': REVIEW})
        for method, metadata in [
                ('ListTags', {'origin': REVIEW, 'sid': 'test'}),
                ('SignIn', {'origin': REVIEW}),
                ('DownloadBinary', {'origin': REVIEW}),
                ('GetUser', {'origin': 'https://example.org'})]:
            with self.assertRaises(PermissionDenied):
                self.limits.check(method, None, metadata)

    def test_parallel_logins_and_bounded_memory(self):
        def try_login(_):
            try:
                self.limits.check('SignIn', SimpleNamespace(identity='member'), self.peer)
                return True
            except ResourceExhausted:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(try_login, range(24))), 12)
        for n in range(200):
            self.limits.check('ListTags', None, {'x-san11-web-peer': str(n)})
        self.assertLessEqual(len(self.limits._buckets), 64)
