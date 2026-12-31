# Production releases

The existing Compose project owns the public Caddy container, its certificate
volume, the direct Envoy listener and the database. Keep these containers and
the Git checkout together. Run the workflow from a clean main checkout with
Python 3.8+, flock, curl, Git, Docker Engine with internal bridge networks
and Docker Compose 2.18.1+. Allow capacity
for two application versions during a backend switch.

Visit https://san11pk.org/version to check the active commit and deployment
run. A release remains in verification until public checks and confirmation
succeed. A rollback restores the old version record along with its routes.
Run `GITHUB_SHA=<full-commit> python3 scripts/check_live.py --confirmed`
to compare the expected SHA and homepage digest against the live site.

## Normal operation

1. CI checks the commit on main. The VM fetches main and stages the tested
   SHA. A newer push cannot silently change the release being tested.
2. For frontend changes the VM extracts the Angular build from an isolated
   image, checks its entry points and copies it into the inactive web root.
   One previous generation of JS and CSS is kept for already open tabs.
   The API and worker stay in place on frontend-only releases.
3. For API changes the VM starts the other Compose project from a source
   snapshot under `.git/releases/`. Both versions use the existing database.
   The candidate gateway must reach its backend before Caddy accepts traffic.
   The helper renders a private application.json per slot from the resolved
   Compose model. Only back-end, gateway, envoy and auto-approval are included.
   Never run the raw release overlays directly. The rendered model removes
   inherited dependencies and published ports before any container is created.
   Only internal bridge networks can be attached to Caddy, PostgreSQL and
   the legacy Envoy. Their original default routes stay in place. The API and
   worker also join an outbound network per slot for cloud services.
4. Caddy gracefully reloads the routing file. The VM checks the homepage
   digest, REST health and a gRPC-Web ListTags call through local HTTPS.
   Only one approval worker runs at a time. A failed VM check restores the
   prior config. A failed public check tells the VM to roll back as well.
5. Successful public checks allow the old API to drain for 30 seconds before
   cleanup. Very long requests can still be interrupted. The checkout then
   advances by fast-forward. Workflow-only releases verify the running site
   without replacing its processes.

The web directories and live Caddyfile survive a container restart in its
writable layer. Recreating that container discards them. Avoid Compose
reconciliation, volume pruning and manual pulls during normal releases.
The certificate volume must survive maintenance.

## Checks and recovery

Run `python3 scripts/test-release.py` to exercise the switch with a private
local CA, disposable Compose projects and stand-ins for the app and database.
Production credentials and public certificates are not used.

On the VM, inspect the active config and status from the repository root.

```sh
docker compose -f compose.yaml -f compose.prod.yaml exec -T front-end head -1 /etc/caddy/Caddyfile
docker compose ls
curl -fsS https://api.san11pk.org/v1/healthz
```

If an SSH session dies between the switch and confirmation, a pending record
blocks another switch. Check the Actions run and the live frontend and API.
Use the pending SHA and the same script from that commit. From the VM checkout,
set RESULT to `success` only after verifying the release. Use `failure` to
restore the old version if checks failed. Once cleanup has been confirmed,
only resuming `success` is safe and the script rejects rollback.

```sh
SHA=$(python3 -c 'import json; print(json.load(open(".git/releases/pending.json"))["sha"])')
git show "$SHA:scripts/release.py" | flock -n .git/release.lock python3 - "${RESULT:?}" "$SHA"
```

After a completed release, revert the application change via a new reviewed PR.

## Installation and maintenance

Database migrations run on backend startup. Changes to migrations, database
files, base and production Compose files or the frontend image definition
therefore require a planned maintenance release. Hot release stops before
switching when these inputs change. Review schema compatibility and backups
first. With CI idle and no pending transition, fast-forward the VM checkout
to the reviewed SHA, then run `make deploy-prod`. This rebuilds before
stopping release slots and recreating the base stack. Check both public
endpoints and open the catalog before resuming normal releases. Database
changes cannot be undone by restoring Caddy routes.
