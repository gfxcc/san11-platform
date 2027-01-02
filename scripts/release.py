"""Switch the production Caddy in place. Run from the VM checkout, under flock."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


DRAIN_SECONDS = 30
STOP_SECONDS = 30
ROOT = Path.cwd()
STATE = ROOT / '.git' / 'releases'
BASE = ['docker', 'compose', '-f', 'compose.yaml', '-f', 'compose.prod.yaml']
API = ['back-end', 'gateway', 'envoy']
WORKER = 'auto-approval'
CONFIG = '/etc/caddy/Caddyfile'
STABLE = '# release selector v1\n'
DOMAIN = 'san11pk.org'


def run(*args, capture=False, **kw):
    result = subprocess.run(args, check=True, stdout=subprocess.PIPE if capture else None, **kw)
    if capture:
        return result.stdout


def output(*args):
    return run(*args, capture=True).decode().strip()


def retry(check, attempts=15):
    for attempt in range(attempts):
        try:
            check()
            return
        except (subprocess.CalledProcessError, ValueError):
            if attempt == attempts - 1:
                raise
            time.sleep(2)


def require(value, message):
    if not value:
        raise ValueError(message)


def snapshot(sha, directory, *paths):
    directory.mkdir(parents=True)
    # Export the tested revision, never a moving branch or untracked VM files.
    archive = run('git', 'archive', sha, '--', *paths, capture=True)
    # Git archives have second-resolution mtimes. BuildKit can otherwise
    # reuse stale inputs for consecutive same-size edits within one second.
    run('tar', '-xm', '-C', directory, input=archive)


def service(compose, name):
    cid = output(*compose, 'ps', '-q', name)
    require(re.fullmatch('[0-9a-f]{12,64}', cid), f'Expected one running {name}')
    return cid


def hostname(compose, name):
    return output('docker', 'inspect', '-f', '{{.Name}}', service(compose, name)).lstrip('/')


def other(slot):
    return 'green' if slot == 'blue' else 'blue'


def api_compose(slot):
    if slot == 'legacy':
        return BASE
    root = STATE / slot
    prefix = ['docker', 'compose', '-p', f'{PROJECT}-{slot}']
    model = root / 'application.json'
    if model.exists():
        return [*prefix, '-f', model]
    # Existing slots created with the older three-file deployment still
    # need their original Compose project for rollback and cleanup.
    return [*prefix, '-f', root / 'compose.yaml', '-f', root / 'compose.prod.yaml',
            '-f', root / 'compose.release.yaml']


def render_application(slot):
    # Compose 2.18 can silently retain ports and dependencies with !reset.
    # Resolve production paths/env once, then use a closed set of services.
    config = json.loads(output(*api_compose(slot), 'config', '--format', 'json'))
    services = {name: config['services'][name] for name in API + [WORKER]}
    for service_config in services.values():
        service_config.pop('depends_on', None)
        service_config.pop('ports', None)
    model = {'services': services, 'networks': config['networks']}
    path = STATE / slot / 'application.json'
    # The second Compose parse must not expand already-resolved dollar signs.
    with path.open('x') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(json.dumps(model).replace('$', '$$'))
    app = api_compose(slot)
    effective = json.loads(output(*app, 'config', '--format', 'json'))['services']
    require(set(effective) == set(services), 'Unexpected standby service')
    for name, spec in effective.items():
        require(not spec.get('ports') and not spec.get('depends_on'),
                f'Unsafe standby configuration for {name}')
    return app


def detach(slot):
    # Remove only a previous inactive release. Never run down on the base project.
    require(slot in ('blue', 'green'), 'Invalid standby slot')
    root = STATE / slot
    if not root.exists():
        return
    network = f'{PROJECT}-{slot}_default'
    if network in output('docker', 'network', 'ls', '--format', '{{.Name}}').splitlines():
        members = json.loads(output('docker', 'network', 'inspect', network))[0]['Containers']
        # Close upstream keep-alive connections while the edge can still
        # receive FIN. Otherwise a re-created slot can inherit stale sockets.
        if EDGE in (members or {}) and (root / 'compose.release.yaml').exists():
            run(*api_compose(slot), 'stop', '-t', str(STOP_SECONDS), 'gateway', 'envoy')
        for cid in (EDGE, DB, service(BASE, 'envoy')):
            if cid in members:
                run('docker', 'network', 'disconnect', network, cid)
    if (root / 'compose.release.yaml').exists():
        run(*api_compose(slot), 'down')
    shutil.rmtree(root)


def connect_internal(network, container, *options):
    # A second Internet gateway can remap published ports. Only attach live
    # containers to a private network that cannot supply a default route.
    details = json.loads(output('docker', 'network', 'inspect', network))[0]
    require(details['Internal'] and details['Driver'] == 'bridge',
            'Refusing to attach a live service to a routable release network')
    if container not in (details['Containers'] or {}):
        run('docker', 'network', 'connect', *options, network, container)


def prepare_api(sha, slot):
    detach(slot)
    snapshot(sha, STATE / slot, 'compose.yaml', 'compose.prod.yaml',
             'compose.release.yaml', 'back-end')
    run('docker', 'compose', 'version')
    app = render_application(slot)
    run(*app, 'build', 'back-end', 'gateway', WORKER)
    run(*app, 'create', '--no-build', *API, WORKER)
    network = f'{PROJECT}-{slot}_default'
    connect_internal(network, DB, '--alias', 'db')
    run(*app, 'start', *API)
    gateway = service(app, 'gateway')

    def health():
        result = output('docker', 'exec', gateway, 'curl', '-fsS', '--noproxy', '*', '--max-time', '5',
                        'http://localhost:8081/v1/healthz')
        require(json.loads(result).get('status') == 'ok', 'Standby API is unhealthy')
        probe_tags(['docker', 'exec', '-i', gateway, 'curl'], 'http://envoy:8091')

    retry(health, 30)
    connect_internal(network, EDGE)
    return app


def edge(*args, **kw):
    return run('docker', 'exec', '-i', EDGE, *args, **kw)


def check_upstreams(slot, app):
    # Compose v2 gives every slot a distinct, stable DNS name. Do not switch
    # if the host uses a different naming scheme (e.g. compatibility mode).
    prefix = PROJECT if slot == 'legacy' else f'{PROJECT}-{slot}'
    for name in ('gateway', 'envoy'):
        require(hostname(app, name) == f'{prefix}-{name}-1', 'Unexpected Compose hostname')


def stable_config(template):
    # Only legacy <-> blue and blue <-> green transitions are possible. Blue
    # is the default so just one marker changes on either transition. A request
    # spanning the rename always resolves to one of the two live upstreams.
    require(re.fullmatch('[a-z0-9][a-z0-9_-]*', PROJECT), 'Invalid Compose project')
    selector = """(release_upstreams) {
    vars upstream PROJECT-blue
    @green file {
        root /etc/caddy/current
        try_files green
    }
    vars @green upstream PROJECT-green
    @legacy file {
        root /etc/caddy/current
        try_files legacy
    }
    vars @legacy upstream PROJECT
}

""".replace('PROJECT', PROJECT)
    version = """    redir /version /assets/version.html 302
    handle /version.json {
        root * /etc/caddy/current
        header Content-Type application/json
        header Cache-Control "no-store"
        file_server
    }
"""
    site = '{$DOMAIN} {\n'
    require(template.count('\n' + site) == 1, 'Missing production site block')
    for host in ('{$DOMAIN}', 'api.{$DOMAIN}', 'api.{$DOMAIN}:8090', 'http://{$DOMAIN}:8081'):
        marker = '\n' + host + ' {\n'
        require(template.count(marker) == 1, 'Unexpected Caddy site block')
        template = template.replace(marker, marker + '    import release_upstreams\n')
    return STABLE + (template.replace('\n' + site, '\n' + selector + site + version)
                     .replace('root * /srv', 'root * /etc/caddy/current/web')
                     .replace('reverse_proxy gateway:', 'reverse_proxy {http.vars.upstream}-gateway-1:')
                     .replace('reverse_proxy envoy:', 'reverse_proxy {http.vars.upstream}-envoy-1:'))


def select_release(slot):
    require(slot in ('release-a', 'release-b'), 'Invalid routing slot')
    # Both links are on the same filesystem. Never unlink the live path.
    edge('sh', '-ec', """
        cd /etc/caddy
        ln -sfn "$1" next-link
        mv -Tf next-link current
    """, 'select', slot)


def stage_release(slot, sha, api, root, manifest):
    require(slot in ('release-a', 'release-b') and api in ('blue', 'green', 'legacy'),
            'Invalid release')
    edge('sh', '-ec', """
        cd /etc/caddy
        test "$(readlink current || true)" != "$1"
        rm -rf "$1"
        mkdir "$1"
        cd "$1"
        ln -s "$4" web
        touch "$3"
        echo "# release $2 $3 $4" > state
        cat > version.json
    """, 'stage', slot, sha, api, root, input=manifest.encode())


def reload_edge(config):
    # Write the startup config only after Caddy accepts the graceful reload.
    edge('sh', '-ec', '''
        cat > /etc/caddy/next
        caddy reload --adapter caddyfile --config /etc/caddy/next
        mv /etc/caddy/next /etc/caddy/Caddyfile
    ''', input=config.encode())


def prepare_web(sha, root, previous):
    require(root in ('/web-blue', '/web-green') and root != previous, 'Invalid web slot')
    with tempfile.TemporaryDirectory(dir=STATE) as tmp:
        src = Path(tmp) / 'source'
        snapshot(sha, src, 'front-end')
        image = f'{PROJECT}-web:{root[5:]}'
        run('docker', 'build', '--build-arg', 'ENV=production', '--build-arg',
            'CADDYFILE=Caddyfile', '-t', image, src / 'front-end')
        candidate = output('docker', 'create', '--network', 'none', image)
        site = Path(tmp) / 'site'
        try:
            run('docker', 'cp', candidate + ':/srv', site)
        finally:
            run('docker', 'rm', '-v', candidate)
        index = (site / 'index.html').read_bytes()
        entries = re.findall(r'(?:src|href)="([\w.-]+\.(?:js|css))"', index.decode())
        require(b'<app-root' in index and any(name.startswith('main-') for name in entries)
                and all((site / name).stat().st_size for name in entries),
                'Missing Angular entry points')
        # Keep one generation of lazy bundles for tabs opened before the switch.
        edge('sh', '-ec', 'rm -rf "$1" && mkdir "$1"', 'stage', root)
        run('docker', 'cp', str(site) + '/.', EDGE + ':' + root)
        edge('sh', '-ec', '''
            cd "$1"
            ls *.js *.css > "$1.files"
            cd "$2"
            if [ ! -f "$2.files" ]; then ls *.js *.css > "$2.files"; fi
            while read -r file; do
                if [ ! -e "$1/$file" ]; then cp "$file" "$1/"; fi
            done < "$2.files"
        ''', 'stage', root, previous)
        return hashlib.sha256(index).hexdigest()


def verify(digest, sha):
    def get(host, path):
        return run('curl', '-fsS', '--max-time', '8', '--noproxy', '*',
                   '--resolve', host + ':443:127.0.0.1', 'https://' + host + path,
                   capture=True)
    require(hashlib.sha256(get(DOMAIN, '/')).hexdigest() == digest, 'Wrong homepage')
    info = json.loads(get(DOMAIN, '/version.json'))
    require(info['sha'] == sha and info['indexSha256'] == digest, 'Wrong live version')
    require(json.loads(get('api.' + DOMAIN, '/v1/healthz')).get('status') == 'ok',
            'API is unhealthy')
    host = 'api.' + DOMAIN
    probe_tags(['curl', '--resolve', host + ':8090:127.0.0.1'], 'https://' + host + ':8090')


def probe_tags(command, origin):
    # One uncompressed gRPC-Web frame with ListTagsRequest.parent = categories/1.
    payload = b'\x0a\x0ccategories/1'
    frame = b'\x00' + len(payload).to_bytes(4, 'big') + payload
    response = run(*command, '-fsS', '--max-time', '8', '--noproxy', '*',
                   '-H', 'x-grpc-web: 1', '-H', 'Content-Type: application/grpc-web+proto',
                   '--data-binary', '@-', origin + '/san11_platform.San11Platform/ListTags',
                   input=frame, capture=True)
    require(re.search(rb'grpc-status: *0\r\n', response), 'gRPC-Web is unhealthy')


def state_from(config):
    if config.startswith(STABLE):
        config = edge('cat', '/etc/caddy/current/state', capture=True).decode()
    marker = re.match(r'# release ([0-9a-f]{40}) (legacy|blue|green) (/srv|/web-blue|/web-green)\n', config)
    if marker:
        return marker.groups()
    require('root * /srv' in config and '# release ' not in config, 'Unknown live configuration')
    return output('git', 'rev-parse', 'HEAD'), 'legacy', '/srv'


def active_config():
    return edge('cat', CONFIG, capture=True).decode()


def version_manifest(sha, digest):
    run_id = os.getenv('GITHUB_RUN_ID', '')
    require(not run_id or run_id.isdigit(), 'Invalid run ID')
    subjects = output('git', 'log', '--first-parent', '-25', '--format=%s', sha).splitlines()
    prs = []
    for title in subjects:
        match = re.search(r'(?:^Merge pull request #([0-9]+) |\(#([0-9]+)\)$)', title)
        if match:
            prs.append(int(match[1] or match[2]))
    return json.dumps({
        'sha': sha, 'runId': run_id, 'indexSha256': digest,
        'switchedAt': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'status': 'verifying', 'recentPRs': prs[:8],
    }, separators=(',', ':'))


def deploy(sha):
    # Compare against what Caddy actually serves, including after a rollback.
    old = active_config()
    previous, api, root = state_from(old)
    changes = output('git', 'diff', '--no-renames', '--name-only', previous, sha).splitlines()
    require(not any(p.startswith(('database/', 'back-end/src/integrations/db/migrations/',
                                  'back-end/src/integrations/db/migrate.py', 'compose.prod.yaml',
                                  'compose.yaml', 'front-end/Dockerfile')) for p in changes),
            'Infrastructure or schema changed. Use the documented maintenance procedure.')
    update_api = any(p.startswith('back-end/') for p in changes)
    update_web = any(p.startswith('front-end/') for p in changes)
    if previous == sha:
        print('Already serving this revision')
        return
    template = output('git', 'show', sha + ':front-end/Caddyfile') + '\n'
    require('root * /srv' in template and 'reverse_proxy gateway:' in template and
            'reverse_proxy envoy:' in template, 'Unexpected Caddyfile layout')
    if update_web:
        new_root = '/web-' + other(root[5:])
        digest = prepare_web(sha, new_root, root)
    else:
        new_root = root
        digest = edge('sha256sum', root + '/index.html', capture=True).decode().split()[0]
    config = stable_config(template)
    current = None
    if old.startswith(STABLE):
        current = edge('readlink', '/etc/caddy/current', capture=True).decode().strip()
        require(current in ('release-a', 'release-b'), 'Unknown live routing slot')
    target = 'release-b' if current == 'release-a' else 'release-a'
    old_app = api_compose(api)
    check_upstreams(api, old_app)
    new_api = other(api) if update_api else api
    if update_api:
        if api == 'legacy' and not current:
            # Pin base DNS before attaching a second network on an initial API deploy.
            pinned = (old.replace('reverse_proxy gateway:', f'reverse_proxy {PROJECT}-gateway-1:')
                      .replace('reverse_proxy envoy:', f'reverse_proxy {PROJECT}-envoy-1:'))
            if pinned != old:
                reload_edge(pinned)
                old = pinned
        try:
            app = prepare_api(sha, new_api)
            check_upstreams(new_api, app)
        except BaseException:
            detach(new_api)
            raise
    backup = {'sha': sha, 'config': old, 'current': current, 'reload': config != old,
              'old_api': api, 'new_api': new_api}
    pending = STATE / 'pending.json'
    staged = pending.with_suffix('.tmp')
    staged.write_text(json.dumps(backup))
    staged.replace(pending)
    try:
        stage_release(target, sha, new_api, new_root, version_manifest(sha, digest))
        # Apply an updated policy before exposing the candidate. On the first
        # migration the old config ignores the link until the initial reload.
        if current and backup['reload']:
            reload_edge(config)
        select_release(target)
        if not current:
            reload_edge(config)
        retry(lambda: verify(digest, sha), 5)
        if update_api:
            run(*old_app, 'stop', WORKER)
            run(*app, 'start', WORKER)
            service(app, WORKER)
        print('Switched to', sha, new_api, new_root, flush=True)
    except BaseException:
        restore(backup)
        pending.unlink()
        raise


def restore(backup):
    if backup['current']:
        select_release(backup['current'])
    if backup['reload']:
        reload_edge(backup['config'])
    if not backup['current']:
        # The pre-migration config is back. Allow a fresh first deployment.
        edge('sh', '-ec', 'rm -f /etc/caddy/current')
    if backup['old_api'] != backup['new_api']:
        run(*api_compose(backup['new_api']), 'stop', WORKER)
        run(*api_compose(backup['old_api']), 'start', WORKER)
        detach(backup['new_api'])
    print('Restored previous routing and worker', flush=True)


def finish(sha, success):
    pending = STATE / 'pending.json'
    if not pending.exists():
        return
    backup = json.loads(pending.read_text())
    require(sha == backup['sha'], 'Different deployment in progress')
    if not success:
        require(not backup.get('confirmed'), 'Cleanup already started; finish with success')
        restore(backup)
    else:
        require(state_from(active_config())[0] == sha, 'Unexpected active release')
        # Cleanup is resumable, but no longer reversible once old containers exit.
        backup['confirmed'] = True
        staged = pending.with_suffix('.tmp')
        staged.write_text(json.dumps(backup))
        staged.replace(pending)
        if backup['old_api'] != backup['new_api']:
            # Allow the old readers to finish before retiring the previous API.
            time.sleep(DRAIN_SECONDS)
            # Keep the legacy Envoy listener on 8091. Its DNS target follows
            # the active backend once the retiring network is disconnected.
            direct = service(BASE, 'envoy')
            target = f"{PROJECT}-{backup['new_api']}_default"
            connect_internal(target, direct)
            if backup['old_api'] == 'legacy':
                run(*BASE, 'stop', '-t', str(STOP_SECONDS), 'gateway', 'back-end')
                run(*BASE, 'rm', '-f', 'gateway', 'back-end', WORKER)
            else:
                detach(backup['old_api'])
        run('git', 'merge', '--ff-only', sha)
        edge('sh', '-ec', """
            cd /etc/caddy/current
            sed 's/"status":"verifying"/"status":"verified"/' version.json > next.json
            mv -f next.json version.json
        """)
    pending.unlink()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['deploy', 'success', 'failure', 'maintenance'])
    parser.add_argument('sha')
    args = parser.parse_args()
    require(re.fullmatch('[0-9a-f]{40}', args.sha), 'Invalid git revision')
    STATE.mkdir(exist_ok=True, mode=0o700)
    os.environ['CREDENTIALS_DIR'] = str(ROOT.parent / 'credentials')
    PROJECT = json.loads(output(*BASE, 'config', '--format', 'json'))['name']
    EDGE, DB = service(BASE, 'front-end'), service(BASE, 'db')
    if args.action == 'maintenance':
        require(not (STATE / 'pending.json').exists(), 'Resolve the unfinished release first')
        for slot in ('blue', 'green'):
            detach(slot)
    elif args.action == 'deploy':
        require(not (STATE / 'pending.json').exists(), 'Resolve the unfinished release first')
        run('git', 'merge-base', '--is-ancestor', 'HEAD', args.sha)
        run('git', 'merge-base', '--is-ancestor', args.sha, 'origin/main')
        run('git', 'diff', '--quiet', 'HEAD')
        deploy(args.sha)
    else:
        finish(args.sha, args.action == 'success')
