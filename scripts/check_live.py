"""Check the public release and independently compare the HTML served to users."""
import hashlib
import json
import os
import sys
import time
import urllib.request


def fetch(path):
    request = urllib.request.Request('https://san11pk.org' + path, headers={'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.read()


def check(expected, confirmed):
    info = json.loads(fetch('/version.json'))
    if info.get('sha') != expected:
        raise ValueError('The live release does not match the workflow commit')
    if info.get('status') not in (['verified'] if confirmed else ['verifying', 'verified']):
        raise ValueError('Unexpected release status')
    html = fetch('/')
    if b'<app-root' not in html or hashlib.sha256(html).hexdigest() != info.get('indexSha256'):
        raise ValueError('The live homepage does not match the deployed build')
    print('Matched production release', expected, info['status'])


if __name__ == '__main__':
    for attempt in range(8):
        try:
            check(os.environ['GITHUB_SHA'], '--confirmed' in sys.argv)
            break
        except (OSError, ValueError, KeyError) as exc:
            if attempt == 7:
                raise
            print('Waiting for matching release:', exc, flush=True)
            time.sleep(4)
