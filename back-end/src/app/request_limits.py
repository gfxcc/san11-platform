"""Small per-process limits for the production web UI and account services.

The public REST gateway does not supply the web edge's peer header. Neither the
client name nor an Origin header is proof of identity. Authorization lives in
the individual handlers, including for non-browser clients.
"""
from collections import OrderedDict
from threading import Lock
from time import monotonic

from core.errors.exceptions import PermissionDenied, ResourceExhausted


REVIEW = 'https://san11pk-review.auralspice2.chatgpt.site'
CATALOG_READS = {'ListPackages', 'SearchPackages', 'ListBinaries', 'ListTags'}


class RequestLimits:
    def __init__(self, clock=monotonic, max_entries=32768):
        self.clock = clock
        self.max_entries = max_entries
        self._buckets = OrderedDict()
        self._lock = Lock()

    def _take(self, group, identity, capacity, seconds):
        # Only process-local integer keys, no raw email addresses, usernames
        # or IP addresses in the bucket cache or logs.
        key = (group, hash(identity))
        with self._lock:
            now = self.clock()
            tokens, last = self._buckets.pop(key, (capacity, now))
            tokens = min(capacity, tokens + (now - last) * capacity / seconds)
            allowed = tokens >= 1
            self._buckets[key] = (tokens - int(allowed), now)
            if len(self._buckets) > self.max_entries:
                self._buckets.popitem(last=False)
        if not allowed:
            raise ResourceExhausted('请求过于频繁，请稍后再试。')

    def check(self, method, request, metadata):
        origin = metadata.get('origin')
        # Also cover the previous direct gRPC-Web listener while it drains.
        if origin and origin != 'https://san11pk.org':
            if origin != REVIEW or method not in CATALOG_READS or metadata.get('sid'):
                raise PermissionDenied('不支持此来源的网页请求。')

        # Caddy replaces this header only on the web listener. Third-party
        # Gateway catalog and download traffic has no web-client quota.
        peer = metadata.get('x-san11-web-peer')
        if peer:
            # Catalog pages can load many author cards in parallel.
            self._take('web', peer, 900, 60)
            if method == 'DownloadBinary':
                self._take('web-download', peer, 60, 60)

        if method == 'SendVerificationCode':
            email = request.email.strip().lower()
            self._take('send-peer', peer, 12, 600)
            self._take('send-cooldown', email, 1, 60)
            self._take('send-hour', email, 6, 3600)
            self._take('send-total', None, 60, 600)
        elif method == 'SignIn':
            self._take('sign-in-peer', peer, 40, 300)
            self._take('sign-in', request.identity.strip().lower(), 12, 300)
        elif method == 'ValidateNewUser':
            self._take('validation', peer, 60, 60)
        elif method in ('VerifyEmail', 'CreateUser', 'UpdatePassword') or (
                method == 'UpdateUser' and metadata.get('x-san11-verification')):
            self._take('verify-peer', peer, 40, 300)
            if method == 'UpdatePassword':
                target = request.name
            elif method == 'VerifyEmail':
                target = request.email
            else:
                target = request.user.email
            self._take('verify-target', target.strip().lower(), 15, 300)


production_limits = RequestLimits()
