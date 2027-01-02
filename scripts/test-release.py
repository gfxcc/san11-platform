"""Isolated Docker exercise: real Caddy routing + disposable app and DB stand-ins."""
import json
import os
from pathlib import Path
import shutil
from unittest.mock import patch
import check_live
import tempfile
import threading

import release as deploy

REPO = Path(__file__).resolve().parents[1]
NAME = 'rolltest-' + str(os.getpid())
os.environ.update(COMPOSE_PROJECT_NAME=NAME, COMPOSE_IGNORE_ORPHANS='1')
DOMAIN = 'san11.test'
BASE = deploy.BASE
run, output = deploy.run, deploy.output


def write(name, data):
    path = Path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)


def fixture():
    # This directory is a new Git checkout with no production mounts or credentials.
    run('git', 'init', '-q', '-b', 'main')
    run('git', 'config', 'user.email', 'test@example.invalid')
    run('git', 'config', 'user.name', 'Release test')
    shutil.copy(REPO / 'compose.release.yaml', '.')
    write('compose.prod.yaml', 'services: {}\n')
    write('compose.yaml', '''
services:
  front-end:
    build: ./front-end
    environment:
      DOMAIN: san11.test
      NO_PROXY: "*"
    ports: ["127.0.0.1::443", "127.0.0.1::8090", "127.0.0.1::8081"]
    volumes: ["../certs:/test-certs:ro"]
  db:
    image: busybox:1.37
    command: sleep 1800
    stop_grace_period: 1s
  back-end:
    build: ./back-end
    command: sleep 1800
    stop_grace_period: 1s
    depends_on: [db, envoy]
  auto-approval:
    build: ./back-end
    command: sleep 1800
    stop_grace_period: 1s
    depends_on: [db]
  gateway:
    build: ./back-end/gateway
    stop_grace_period: 1s
    depends_on: [back-end]
  envoy:
    image: caddy:2.6.4-alpine
    command: caddy run --config /etc/envoy/Caddyfile
    volumes: ["./back-end/envoy:/etc/envoy:ro"]
    ports: ["127.0.0.1::8091"]
''')
    write('front-end/Dockerfile', '''FROM caddy:2.6.4-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY site /srv
''')
    # Load a single SAN certificate synchronously across every reload. Local
    # issuance during the test can race a handshake. Keep verification on and
    # keep the private key outside the checkout, archive and build context.
    certs = Path('../certs').resolve()
    certs.mkdir(mode=0o700)
    run('openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
        '-subj', '/CN=san11.test', '-addext', 'subjectAltName=DNS:san11.test,DNS:api.san11.test',
        '-keyout', certs/'tls.key', '-out', certs/'tls.crt')
    os.environ['CURL_CA_BUNDLE'] = str(certs/'tls.crt')
    caddy = (REPO / 'front-end/Caddyfile').read_text()
    for host in ('{$DOMAIN}', 'api.{$DOMAIN}', 'api.{$DOMAIN}:8090'):
        block = '\n' + host + ' {\n'
        assert caddy.count(block) == 1
        caddy = caddy.replace(block, block + '    tls /test-certs/tls.crt /test-certs/tls.key\n')
    write('front-end/Caddyfile', caddy)
    write('back-end/Dockerfile', 'FROM busybox:1.37\n')
    write('back-end/gateway/Dockerfile', '''FROM busybox:1.37
COPY curl /bin/curl
COPY health /www/v1/healthz
CMD ["httpd","-f","-p","8081","-h","/www"]
''')
    write('back-end/gateway/curl', '''#!/bin/sh
case "$*" in
    *ListTags) cat >/dev/null; wget -Y off -qO- http://envoy:8091/ ;;
    *) wget -Y off -qO- http://127.0.0.1:8081/v1/healthz ;;
esac
''')
    Path('back-end/gateway/curl').chmod(0o755)
    for d in ['src', 'utils', 'envoy']:
        write('back-end/' + d + '/placeholder', '')
    write('back-end/envoy/Caddyfile', ':8091 {\n respond "grpc-status:0\r\n"\n}\n')
    version('one', 'initial')
    run('git', 'branch', 'candidate')
    run(*BASE, 'up', '-d', '--build')
    deploy.ROOT = Path.cwd()
    deploy.STATE = Path('.git/releases').resolve()
    deploy.STATE.mkdir()
    deploy.DOMAIN = DOMAIN
    deploy.DRAIN_SECONDS = 1
    deploy.STOP_SECONDS = 1
    deploy.PROJECT = NAME
    deploy.EDGE = deploy.service(BASE, 'front-end')
    deploy.DB = deploy.service(BASE, 'db')
    os.environ['CREDENTIALS_DIR'] = str(Path('../credentials').resolve())
    port = output(*BASE, 'port', 'front-end', '443').split(':')[-1]
    return [port] + [output(*BASE, 'port', 'front-end', p).split(':')[-1] for p in ('8090', '8081')]


def version(web, api=None):
    for js in Path('front-end/site').glob('*.js'):
        js.unlink()
    write('front-end/site/index.html', f'<app-root>{web}</app-root><script src="main-{web}.js"></script>')
    write(f'front-end/site/main-{web}.js', web)
    write('front-end/site/styles-test.css', 'body{}')
    if api:
        write('back-end/gateway/health', json.dumps({'status':'ok','version':api},separators=(',', ':')))
    run('git', 'add', '.')
    run('git', 'commit', '-qm', web)
    return output('git', 'rev-parse', 'HEAD')


def get(host, path):
    return output('curl', '--noproxy', '*', '--max-time', '5', '-fsS',
                  '--connect-to', f'{host}:443:127.0.0.1:{PORT}', 'https://' + host + path)


def check(web, api):
    assert f'>{web}</app-root>' in get(DOMAIN, '/')
    assert json.loads(get('api.' + DOMAIN, '/v1/healthz'))['version'] == api
    legacy = output('curl', '--noproxy', '*', '--max-time', '5', '-fsS',
                    '--connect-to', f'::127.0.0.1:{LEGACY_PORT}',
                    'http://' + DOMAIN + ':8081/v1/healthz')
    assert json.loads(legacy)['version'] == api


def check_version(sha, status='verified'):
    data = json.loads(get(DOMAIN, '/version.json'))
    assert data['sha'] == sha and data['status'] == status, data
    assert len(data['indexSha256']) == 64 and data['switchedAt'].endswith('Z')
    assert data['runId'] == os.getenv('GITHUB_RUN_ID', '')
    with patch.object(check_live, 'fetch', lambda path: get(DOMAIN, path).encode()):
        check_live.check(sha, status == 'verified')
        try:
            check_live.check('0' * 40, False)
        except ValueError:
            pass
        else:
            raise AssertionError('A stale release was accepted')


def monitor():
    while not stop.is_set():
        try:
            assert '<app-root>' in get(DOMAIN, '/')
            assert json.loads(get('api.' + DOMAIN, '/v1/healthz'))['status'] == 'ok'
            result = output('curl', '--noproxy', '*', '--max-time', '5', '-fsS',
                            '--connect-to', f'::127.0.0.1:{RPC_PORT}',
                            'https://api.san11.test:8090/san11_platform.San11Platform/ListTags')
            assert 'grpc-status:0' in result
            probes.append(True)
        except Exception as exc:
            errors.append(str(exc))
        stop.wait(0.15)


def default_routes(container):
    lines = output('docker', 'exec', container, 'cat', '/proc/net/route').splitlines()[1:]
    return [line.split()[2] for line in lines if line.split()[1] == '00000000']


def stress_switch(previous, candidate):
    # Keep both slots online while the independent monitor opens fresh TLS
    # connections. Inspect both versions explicitly, including port 8081.
    old = json.loads((deploy.STATE / 'pending.json').read_text())['current']
    new = deploy.edge('readlink', '/etc/caddy/current', capture=True).decode().strip()
    assert old != new
    for _ in range(10):
        deploy.select_release(old)
        check(*previous)
        deploy.select_release(new)
        check(*candidate)


def unexpected_reload(config):
    raise AssertionError('Routine release attempted to reload Caddy')


def exercise():
    deploy.retry(lambda: check('one', 'initial'))
    original = deploy.service(BASE, 'back-end')
    stable = [deploy.EDGE, deploy.DB, deploy.service(BASE, 'envoy')]
    routes = {cid: default_routes(cid) for cid in stable}
    assert all(routes.values())
    try:
        deploy.connect_internal(NAME + '_default', deploy.EDGE)
    except ValueError as error:
        assert 'routable' in str(error)
    else:
        raise AssertionError('A routable network was accepted')
    # The fixture uses random loopback ports and the disposable local CA.
    real_run = deploy.run
    def local_port(*args, **kwargs):
        if args[0] == 'curl' and '--connect-to' not in args:
            port = RPC_PORT if args[-1].endswith('ListTags') else PORT
            args = ('curl', '--connect-to', f'::127.0.0.1:{port}', *args[1:])
        return real_run(*args, **kwargs)
    deploy.run = local_port
    monitor_thread.start()
    run('git', 'switch', '-q', 'candidate')
    web = version('two')
    new = version('three', 'next')
    fourth = version('four', 'last')
    write('.github/workflows/metadata.yml', '# metadata only')
    run('git', 'add', '.github')
    run('git', 'commit', '-qm', 'Test deployment (#123)')
    metadata = output('git', 'rev-parse', 'HEAD')
    write('database/change.sql', '-- requires maintenance')
    run('git', 'add', '.')
    run('git', 'commit', '-qm', 'schema change')
    migration = output('git', 'rev-parse', 'HEAD')
    run('git', 'switch', '-q', 'main')
    with patch.object(deploy, 'reload_edge', wraps=deploy.reload_edge) as initial:
        deploy.deploy(web)
        assert initial.call_count == 1
    # After installation, even a rollback and immediate slot reuse must
    # preserve the original HTTPS listeners.
    deploy.reload_edge = unexpected_reload
    check_version(web, 'verifying')
    check('two', 'initial')
    assert get(DOMAIN, '/main-one.js') == 'one'
    assert deploy.service(BASE, 'back-end') == original
    deploy.finish(web, True)
    check_version(web)
    deploy.deploy(new)
    check('three', 'next')
    model = deploy.STATE / 'blue' / 'application.json'
    assert model.stat().st_mode & 0o777 == 0o600
    standby = json.loads(output(*deploy.api_compose('blue'), 'config', '--format', 'json'))
    assert set(standby['services']) == {'back-end', 'gateway', 'envoy', 'auto-approval'}
    for spec in standby['services'].values():
        assert not spec.get('ports') and not spec.get('depends_on')
    assert standby['networks']['default']['internal']
    check_version(new, 'verifying')
    deploy.finish(new, False)
    check_version(web)
    check('two', 'initial')
    assert deploy.service(BASE, 'auto-approval')
    assert not (deploy.STATE / 'blue').exists()
    deploy.deploy(new)
    deploy.finish(new, True)
    check('three', 'next')
    deploy.deploy(fourth)
    stress_switch(('three', 'next'), ('four', 'last'))
    deploy.finish(fourth, True)
    check_version(fourth)
    check('four', 'last')
    assert not (deploy.STATE / 'blue').exists()
    app = deploy.api_compose('green')
    assert all(default_routes(cid) == routes[cid] for cid in stable)
    for name in ('back-end', 'auto-approval'):
        cid = deploy.service(app, name)
        assert default_routes(cid), 'Missing egress for ' + name
        run('docker', 'exec', cid, 'ping', '-c', '1', '-W', '3', 'db')
    assert not default_routes(deploy.service(app, 'gateway'))
    deploy.deploy(metadata)
    deploy.finish(metadata, True)
    check_version(metadata)
    assert json.loads(get(DOMAIN, '/version.json'))['recentPRs'] == [123]
    try:
        deploy.deploy(migration)
    except ValueError as error:
        assert 'maintenance' in str(error)
    else:
        raise AssertionError('A schema change must not be hot deployed')
    check('four', 'last')
    assert deploy.service(BASE, 'front-end') == deploy.EDGE
    assert deploy.service(BASE, 'db') == deploy.DB
    stop.set()
    monitor_thread.join()
    if errors:
        run('docker', 'logs', '--tail', '30', deploy.EDGE)
    assert not errors, errors[:3]
    assert len(probes) > 5
    print(f'PASS: {len(probes)} homepage/REST/gRPC-Web probe rounds, zero failures',flush=True)


if __name__ == '__main__':
    stop = threading.Event()
    probes, errors = [], []
    monitor_thread = threading.Thread(target=monitor)
    with tempfile.TemporaryDirectory() as temp:
        os.chdir(temp)
        Path('credentials').mkdir()
        Path('test').mkdir()
        os.chdir('test')
        try:
            PORT, RPC_PORT, LEGACY_PORT = fixture()
            exercise()
        finally:
            stop.set()
            if monitor_thread.is_alive():
                monitor_thread.join()
            for color in ['blue','green']:
                if (deploy.STATE/color).exists():
                    deploy.detach(color)
            if Path('compose.yaml').exists():
                run(*BASE, 'down', '-v')
