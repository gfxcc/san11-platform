# [san11-platform](https://san11pk.org)
A web platform to share San11 related tools

![End-to-End System Architecture](resources/images/architecture_diagram.png)

# Usage

## Prepare VM environment (ubuntu)

### Install Dependencies

1. Follow https://docs.docker.com/engine/install/ubuntu/#installation-methods to install docker.

2. Grant permission to current user
```sh
sudo systemctl start docker
sudo usermod -aG docker ${USER}
# apply group membership changes immediately
newgrp docker
```

## Start services
```sh
cd san11-platform
make deploy-prod
```

# Development

## Start backend & frontend

Use Docker Compose v2.24.4 or newer for `!override` in `compose.dev.yaml`.
The development frontend runs at http://localhost:4200 and uses Envoy on port 8091.

```sh
cd san11-platform

make deploy-dev
```

## Development test accounts

The DEV backend seeds deterministic accounts at startup so local manual checks
and browser automation can cover common permission paths without private
credentials. These credentials are only configured for the DEV environment.

| Role | Username | Email | Password | Main coverage |
| --- | --- | --- | --- | --- |
| Admin | `dev_admin` | `dev-admin@san11.local` | `devpass` | Review queue, moderation, admin-only actions |
| Package author | `dev_author` | `dev-author@san11.local` | `devpass` | Author tools, resource editing, screenshot/version workflows |
| Regular user | `dev_user` | `dev-user@san11.local` | `devpass` | Browse, collect, subscribe, comment as a normal user |

The author account owns the seeded package `categories/1/packages/910001`. The
local login page also shows quick-fill buttons for these accounts when using the
default development frontend environment.

## Tests
```sh
make test
```

## Architecture notes

- [Resource model](playbook/resource-model.md): explains how a resource exists
  as storage state, in-memory backend state, and external protobuf/API state.

## Production auto-deploy

GitHub Actions runs the backend and gateway tests, Angular production build,
Playwright suite and production image build in parallel. All five must pass
before a push to `main` can deploy. PRs never deploy.

Run `npm ci` in `front-end` to install the locked dependencies. Commit
`package-lock.json` alongside dependency changes. CI caches downloaded packages
by lockfile. For the same UI setup as CI, start the API services from the repo
root, then let Playwright start and stop Angular on the host.

```sh
docker compose -f compose.yaml -f compose.dev.yaml up -d --build gateway auto-approval
cd front-end
npm ci
npx playwright install --with-deps chromium
PLAYWRIGHT_SERVE_FRONTEND=1 npm run e2e:playwright
```

The production VM stages the exact tested commit while Caddy and PostgreSQL
stay online. The [release runbook](playbook/releases.md) covers the Docker
requirements, health checks, rollback and maintenance path. `make deploy-prod`
is for initial installation or planned maintenance and interrupts service.

Configure these GitHub repository secrets before enabling production deploys:

- `GCP_WORKLOAD_IDENTITY_PROVIDER`
- `GCP_DEPLOY_SERVICE_ACCOUNT`
- `GCP_PROJECT_ID`
- `GCP_ZONE`
- `GCP_PROD_INSTANCE`
- `GCP_PROD_SSH_USER`
- `GCP_PROD_REPO_PATH`

The deploy service account must be allowed to authenticate through the Workload
Identity Provider and must have enough Compute Engine IAM permission to SSH to
the production VM. If the VM uses OS Login, grant the identity access to log in
to the VM; if it uses metadata SSH keys, grant the permissions required for
`gcloud compute ssh` to write SSH metadata.

## [Non-prod Environment](https://github.com/gfxcc/san11-platform/blob/main/dev-logs/nonprod-envs.md)

### Staging
```sh
make deploy-staging
```

### Autopush
```sh
make deploy-autopush
```
