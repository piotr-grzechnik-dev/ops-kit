# Implementation record

## M1: Compose, environment and TLS proxy (2026-12-20)

- Added a pinned n8n/Caddy stack, named volumes, a readiness probe, bounded logs, memory limits and read-only container roots. Only TCP 80/443 are published.
- Caddy protects the editor and first-owner setup with a separate bcrypt password. Production webhook/form paths remain reachable and require workflow-level authentication. Native n8n user management remains mandatory.
- SQLite stores execution and binary data. This intentionally supports a small, single-instance deployment and enables an online database snapshot without racing filesystem attachments.
- Gate passed: ShellCheck 0.11.0, YAML parsing and structural assertions, 17 documented environment variables. Corrected a YAML flow-list comma that would have split the tmpfs mount.
- Limitation: Docker is unavailable locally. No container startup, ACME certificate issuance or VPS deployment has been claimed. Tags and current configuration were checked against official documentation on 2026-12-20.
- Sources: [n8n binary storage](https://docs.n8n.io/hosting/configuration/environment-variables/binary-data/), [Docker firewall behaviour](https://docs.docker.com/engine/network/packet-filtering-firewalls/), [Caddy basic_auth](https://caddyserver.com/docs/caddyfile/directives/basic_auth).
- Time: completed on 2026-12-20; elapsed wall time was not instrumented.

## M2: Ubuntu provisioning and repeatability (2026-12-20)

- Added provisioning for base security updates, official Docker apt repository, Compose plugin, deploy public-key login, SSH password restrictions, fail2ban, UFW and timezone. Existing firewall rules and authorized keys are preserved.
- `--dry-run` is read-only. `--simulate-root` models managed files and service/package state without invoking host package managers, firewall or service controls.
- Gate passed: ShellCheck, YAML validation and two unittest scenarios. Assertions cover two identical dry-run plans, no dry-run writes, initial simulated apply, zero changes on second apply, unchanged file modification times, drift repair and missing-key rejection.
- Limitations: this is a planner/state-model test, not a second run on an Ubuntu VM. Docker group membership is root-equivalent. Existing extra firewall rules require review; the script never silently resets them.
- Time: completed on 2026-12-20; elapsed wall time was not instrumented.

## M3: Online backup, fresh restore and bounded watchdog (2026-12-20)

- Added Bash entry points with a Python standard-library helper. Environment files are parsed as data, never sourced. Secrets and captured command output are not logged.
- Backup uses SQLite's online backup API (including WAL), stable-file checks, a manifest, rclone crypt, a full decrypted read-back comparison and retention scoped to this project's archive names. Filesystem payloads are rejected. Plaintext staging has restrictive permissions and is removed on normal/error exit.
- Restore validates archive paths, types, checksums, database integrity and the original encryption key before writing. It requires a fresh, unattached volume and refuses to replace different data. Services are not started.
- Watchdog checks readiness, counts consecutive failures, applies a restart cooldown, skips deliberately stopped/starting containers and can post a redacted alert to an independent HTTPS receiver.
- Gate passed: ShellCheck, YAML/environment validation and **17 offline tests**, including real rclone encryption/decryption, backup/restore roundtrip, repeated restore, active WAL writes, retentions, mutation rejection, corruption, unsafe archive members, wrong keys, locks, dry-run no-writes and watchdog thresholds. Final run: 7.528 seconds.
- Downloaded official standalone Compose 5.8.1 and verified its published SHA256. `compose config --quiet` passed locally without a Docker daemon. Container startup remains untested.
- Test tools: rclone 1.76.1 and ShellCheck 0.11.0, official release checksums verified. Test credentials were generated in temporary directories, not committed. Tests contact neither a VPS nor a remote backup service.
- During checks, isolated each malformed-archive fixture and changed a verification reader to read-only: a read/write SQLite connection can legitimately alter database bytes, which restore correctly refuses to overwrite.
- Limitations: no Ubuntu host provisioning, actual n8n schema/credential restoration, remote object storage, TLS issuance or external alert delivery was tested. Caddy certificate volumes can be regenerated and are not in the application backup. The remote credential still permits deletion; provider-side versioning/immutability is outside the script's retention guarantee.
- Time: completed on 2026-12-20; elapsed wall time was not instrumented.

## M4: Runbooks, learning path, CI and release review (2026-12-20)

- Added Polish deployment instructions with a 55-minute planning budget, a complete 17-variable source/reference table, an isolated restore drill, a client handover checklist and a ten-step Docker learning path. The deployment-time target is not a measured result.
- Added English README, MIT licence for Piotr Grzechnik, changelog, ignored private/generated artifacts and an Ubuntu CI matrix for Python 3.11/3.12. CI invokes the same `bash scripts/check.sh` entry point used locally.
- Extended validation to reject duplicate YAML keys, check every environment variable is used and documented, verify CI structure and check local Markdown links.
- Release review added running-image/configuration agreement before backup, full environment stability during snapshot, provisioning permission repair and canonical SSH CIDR handling. Caddy's request-body ceiling allows multipart overhead above the 16 MiB file limit.
- Final gate passed: **18 offline tests, 8.290 seconds**, ShellCheck with no findings, YAML/environment/link validation, standalone **Docker Compose 5.8.1 `config --quiet`**, and native **Caddy 2.11.9 configuration adaptation** with no warnings. The repeat-provision test also checks permission drift repair.
- Local environment: macOS, Bash 3.2, Python 3.14.8, PyYAML 6.0.5, ShellCheck 0.11.0, rclone 1.76.1. Python 3.11/3.12 execution is configured in CI but has not been observed on hosted runners yet.
- Sanity grep of publishable source/documentation (excluding the virtual environment and Git internals) found **zero matches** for private-key headers, common provider-token patterns, prior-project names or personal absolute filesystem paths. Manual review confirmed example values/placeholders only. This is a scoped source review, not a universal secret-detection guarantee.
- Publication placeholders are intentional configuration inputs in `compose/.env.example` and `docs/ZMIENNE.md`. GitHub badge uses `piotr-grzechnik-dev/ops-kit`; it becomes meaningful after publication and the first CI run. No repository was pushed and no VPS was changed.
- Still requires live acceptance: actual Ubuntu provisioning and repeat run, image startup, native n8n login/2FA, DNS/TLS issuance, cloud-storage permissions, real n8n restore including credentials and attachments, independent alert delivery, and deployment/recovery timing. These checks are explicit in the handover checklist.
- Time: completed on 2026-12-20; total implementation elapsed time was not instrumented.

### Primary references checked on 2026-12-20

- [Docker on Ubuntu](https://docs.docker.com/engine/install/ubuntu/) and [published ports/firewall behaviour](https://docs.docker.com/engine/network/packet-filtering-firewalls/).
- [n8n release 3.6.8](https://github.com/n8n-io/n8n/releases/tag/n8n@3.6.8), [storage configuration](https://docs.n8n.io/hosting/configuration/environment-variables/binary-data/), [external/execution storage](https://docs.n8n.io/deploy/host-n8n/configure-n8n/scaling/use-external-storage.md), and [CLI administration](https://docs.n8n.io/hosting/cli-commands/).
- [Caddy release 2.11.9](https://github.com/caddyserver/caddy/releases/tag/v2.11.9), [rclone crypt](https://rclone.org/crypt/), and [Python SQLite backup](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup).
- Verification binaries came from official releases with published checksums checked before execution. They are local verification tools, not vendored dependencies.
