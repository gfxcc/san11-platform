"""Exercise the gRPC-Web listener of the local dev stack only."""
import os
import unittest
from http.client import HTTPConnection

WEB = 'https://san11pk.org'
PREVIEW = 'https://san11pk-review.auralspice2.chatgpt.site'
API = 'api.san11pk.org:8090'
SERVICE = '/san11_platform.San11Platform/'
HEADERS = 'content-type,x-grpc-web,sid,client,x-san11-verification'


def call(origin, rpc, *, host=API, preflight=True):
    headers = {'Host': host}
    if origin is not None:
        headers['Origin'] = origin
    method, body = 'OPTIONS', None
    if preflight:
        headers['Access-Control-Request-Method'] = 'POST'
        headers['Access-Control-Request-Headers'] = HEADERS
    else:
        method = 'POST'
        headers.update({'x-grpc-web': '1', 'Content-Type': 'application/grpc-web+proto'})
        payload = b'\x0a\x0ccategories/1' if rpc == 'ListTags' else b''
        body = b'\0' + len(payload).to_bytes(4, 'big') + payload
    conn = HTTPConnection('127.0.0.1', int(os.getenv('TEST_ENVOY_PORT', 8091)), timeout=8)
    try:
        conn.request(method, SERVICE + rpc, body=body, headers=headers)
        response = conn.getresponse()
        return response.status, response.headers, response.read()
    finally:
        conn.close()


class WebOrigins(unittest.TestCase):
    def test_preflight(self):
        for origin, host, rpc in [
                (WEB, API, 'UpdateUser'),
                ('http://localhost:4200', 'api.localhost:8091', 'ListTags'),
                *((PREVIEW, API, name) for name in
                  ('ListTags', 'ListPackages', 'SearchPackages', 'ListBinaries'))]:
            with self.subTest(origin=origin, rpc=rpc):
                status, headers, _ = call(origin, rpc, host=host)
                self.assertEqual(status, 200)
                self.assertEqual(headers.get('Access-Control-Allow-Origin'), origin)
                self.assertTrue(set(HEADERS.split(',')) <=
                                set(headers['Access-Control-Allow-Headers'].split(',')))

    def test_denied_even_with_cached_preflight(self):
        for origin, rpc in [
                ('https://unrelated.invalid', 'ListTags'), ('null', 'ListTags'),
                ('http://localhost:4200', 'ListTags'),
                (PREVIEW, 'GetUser'), (PREVIEW, 'SignIn'), (PREVIEW, 'DownloadBinary')]:
            for preflight in (True, False):
                with self.subTest(origin=origin, rpc=rpc, preflight=preflight):
                    status, headers, _ = call(origin, rpc, preflight=preflight)
                    self.assertEqual(status, 403)
                    self.assertIsNone(headers.get('Access-Control-Allow-Origin'))

    def test_catalog(self):
        for origin in (WEB, PREVIEW, None):
            with self.subTest(origin=origin):
                status, headers, data = call(origin, 'ListTags', preflight=False)
                self.assertEqual(status, 200)
                self.assertEqual(headers.get('Access-Control-Allow-Origin'), origin)
                self.assertRegex(data, rb'grpc-status: *0\r\n')


if __name__ == '__main__':
    unittest.main()
