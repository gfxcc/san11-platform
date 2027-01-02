"""Read-only deployment gate for anonymous third-party clients."""
import json
import re
import time
from urllib.request import Request, urlopen


def fetch(path):
    req = Request("https://api.san11pk.org/v1/" + path, headers={"Cache-Control": "no-cache"})
    with urlopen(req, timeout=8) as res:
        return json.load(res)


def check(get=fetch):
    for category in (1, 2, 3, 4):
        parent = f'categories/{category}/packages'
        catalog = get(parent + '?pageSize=10')
        for item in catalog['packages']:
            if item.get('state') != 'NORMAL':
                raise ValueError('Unexpected public package state')
            name = item['name']
            if not re.fullmatch(parent + '/[0-9]+', name):
                raise ValueError('Invalid package identifier')
            versions = get(name + '/binaries?pageSize=1')['binaries']
            if not isinstance(versions, list):
                raise ValueError('Invalid version list')
            if versions and not re.fullmatch(name + '/binaries/[0-9]+', versions[0]['name']):
                raise ValueError('Invalid version identifier')
            return
    raise ValueError('No published package available for verification')


if __name__ == '__main__':
    for attempt in range(3):
        try:
            check()
            print('Verified anonymous catalog and versions without downloading')
            break
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            if attempt == 2:
                raise
            print('Retrying public Gateway check:', type(error).__name__, flush=True)
            time.sleep(3)
