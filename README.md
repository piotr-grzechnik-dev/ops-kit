# ops-kit

[![CI](https://github.com/piotr-grzechnik-dev/ops-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/piotr-grzechnik-dev/ops-kit/actions/workflows/ci.yml)

One client, one Ubuntu 24.04 VPS, one automation stack. n8n behind Caddy, repeatable provisioning, encrypted online backups, conservative restore and a bounded watchdog.

The target is a **60-minute initial setup**, assuming DNS, SSH access and a backup account are ready. It is an operating procedure, not a measured deployment-time guarantee or an availability SLA.

## Start here

1. Follow [WDROZENIE.md](docs/WDROZENIE.md), the timed Polish runbook.
2. Fill [compose/.env.example](compose/.env.example) using the [environment reference](docs/ZMIENNE.md).
3. Perform the [restore drill](docs/ODTWARZANIE.md), then complete the [handover checklist](docs/CHECKLISTA_PRZEKAZANIA.md).

Learning Docker? Start with [10 practical steps](docs/NAUKA_DOCKERA.md). Each step refers to a file or command in this repository.

```text
Internet -> Caddy :443 -> n8n :5678 (private Compose network)
                           |
                     named data volume
                           |
           SQLite online snapshot + stable settings
                           |
               tar -> rclone crypt -> remote storage

cron -> readiness check -> failure threshold / cooldown -> restart + alert
```

## Why this exists

A working workflow needs an operating environment: recoverable data, controlled access and a clear owner when something fails. This kit makes those decisions visible and repeatable for small client installations. It also provides a compact codebase from which to learn Docker and everyday operations.

## What is included

| Entry point | Behaviour |
|---|---|
| `scripts/provision.sh` | Ubuntu packages, official Docker repository, deploy user, SSH restrictions, UFW, fail2ban, timezone |
| `scripts/check-env.sh` | Validates configuration without evaluating shell expressions |
| `scripts/backup.sh` | Online SQLite snapshot, tar archive, crypt upload, full read-back, scoped retention |
| `scripts/restore.sh` | Checks archive and original key, restores to a fresh unattached volume, never starts n8n |
| `scripts/watchdog.sh` | Readiness probe, consecutive failures, restart cooldown, optional independent HTTPS alert |
| `scripts/check.sh` | ShellCheck, YAML/environment checks and offline integration tests |

All Bash entry points support `--dry-run`. The Python helper uses only the standard library and handles archive validation and SQLite snapshots. Runtime dependencies are installed by provisioning. Nothing installs a cron job automatically.

## Design and boundaries

- Images are version-pinned. The editor has a Caddy bcrypt gate, followed by native n8n owner login. `N8N_USER`/`N8N_PASS` configure **Caddy**, not the removed n8n Basic Auth feature.
- Public production webhooks/forms bypass the editor gate. Authenticate and validate them in each workflow. Test-webhook paths remain protected. Public chat needs rate limits at an upstream edge before exposure.
- SQLite and database-backed attachments keep this small-instance backup coherent. This is not a queue-mode, high-availability or multi-client platform. Large files, community nodes and filesystem payloads are outside the baseline. PostgreSQL is the migration path for higher load.
- The live database is copied with SQLite's backup API, not by tarring an open database file. Backup does not stop containers. Concurrent static-settings changes cause a retryable failure.
- Repeating provisioning is intended to make no changes after convergence. Backup intentionally creates a new recovery point per run. Restore is a no-op for identical content and refuses different content. Watchdog persists attempts before restart to avoid restart storms.
- Docker group membership grants root-equivalent access. Docker published ports bypass parts of UFW; only Caddy ports are published here. The cloud firewall remains a separate control.
- Encryption protects remote backup contents, not a compromised running VPS. Keep rclone credentials and the original n8n encryption key in an independent password manager. Remote retention is not immutable storage.

## Run the checks

On Ubuntu (development machine or CI runner):

```bash
sudo apt-get update
sudo apt-get install -y shellcheck rclone python3-venv openssh-client
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-check.txt
bash scripts/check.sh
```

On macOS, install Python 3.11+, ShellCheck and rclone first (for example with Homebrew), then run the same virtual-environment and check commands. Docker is optional for offline checks. If Compose is installed, the checker additionally runs `config --quiet`; otherwise it clearly reports the static-only check.

Tests use temporary SQLite databases and a **real rclone crypt remote backed by a temporary local directory**. They never provision the host, contact a customer, send alerts or start Docker containers. SSH keys and encryption passwords are temporary test data. CI repeats these checks on Ubuntu with Python 3.11/3.12.

## Verification status

Local ShellCheck, YAML/environment checks, encrypted backup/restore and simulated provisioning passed. Native Compose configuration validation and Caddy adaptation also passed. See [SUMMARY.md](SUMMARY.md) for precise evidence and limitations. Actual Ubuntu provisioning, n8n startup, ACME TLS and a real application restore still require the runbook's VPS acceptance checks. CI is configured; a hosted CI run has not yet been observed.

## Licence and author

MIT, copyright Piotr Grzechnik. See [LICENSE](LICENSE). n8n, Caddy, Docker and rclone retain their own licences; review n8n's licence for your client-service model.

Piotr Grzechnik, AI Solutions Architect.
