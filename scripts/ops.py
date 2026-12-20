"""Standard-library implementation behind the small Bash entry points.

No dotenv evaluation, shell interpolation, container stopping during backup,
or application arguments in alerts. The fixture mode never calls Docker.
"""
import argparse
import configparser
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
KEYS = set('COMPOSE_PROJECT_NAME DOMAIN TLS_EMAIL TZ N8N_IMAGE CADDY_IMAGE N8N_USER N8N_PASS '
           'N8N_ENCRYPTION_KEY BACKUP_REMOTE BACKUP_RCLONE_CONFIG BACKUP_KEEP BACKUP_WORK_DIR '
           'WATCHDOG_STATE_DIR WATCHDOG_FAILURES WATCHDOG_COOLDOWN ALERT_WEBHOOK_URL'.split())
ARCHIVE = re.compile(r'ops-kit-\d{8}T\d{6}Z-[a-f0-9]{12}\.tar\.gz')


class OpsError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise OpsError(message)


def run(args, *, input_text=None, timeout=120):
    try:
        child_env = dict(os.environ)
        if Path(args[0]).name == 'rclone':
            child_env = {k: v for k, v in child_env.items() if not k.startswith('RCLONE_')}
        result = subprocess.run(args, input=input_text, text=True, capture_output=True, timeout=timeout, env=child_env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OpsError(f'{Path(args[0]).name}: unavailable or timed out') from exc
    # Never echo command arguments or captured output: either may contain secrets.
    require(result.returncode == 0, f'{Path(args[0]).name}: command failed (exit {result.returncode})')
    return result.stdout.strip()


def private_file(path):
    require(path.is_file() and not path.is_symlink(), 'Expected a regular private configuration file')
    require(path.stat().st_mode & 0o077 == 0, 'Configuration permissions must be 600 (or stricter)')


def environment(path, dry=False):
    require(path.is_file(), 'Environment file missing; copy compose/.env.example first')
    if not dry:
        private_file(path)
    values = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key, separator, value = line.partition('=')
        require(separator and key in KEYS and key not in values, 'Unknown or duplicate environment key')
        if key == 'N8N_PASS' and not dry:
            require(value.startswith("'") and value.endswith("'"), 'Single-quote N8N_PASS to preserve dollar signs in Compose')
        if value.startswith("'"):
            require(value.endswith("'") and "'" not in value[1:-1], f'Invalid quotes: {key}')
            value = value[1:-1]
        require(not any(c in value for c in ('\x00', '\r', '\n', '`', '"')) and '$(' not in value,
                f'Unsupported environment syntax: {key}')
        values[key] = value
    require(set(values) == KEYS, 'Environment must contain exactly the keys in .env.example')
    require(re.fullmatch(r'[a-z][a-z0-9-]{0,40}', values['COMPOSE_PROJECT_NAME']), 'Invalid project name')
    ZoneInfo(values['TZ'])
    for name in ('BACKUP_KEEP', 'WATCHDOG_FAILURES', 'WATCHDOG_COOLDOWN'):
        require(values[name].isdigit() and 1 <= int(values[name]) <= 100000, f'Invalid {name}')
    for name in ('BACKUP_WORK_DIR', 'WATCHDOG_STATE_DIR', 'BACKUP_RCLONE_CONFIG'):
        require(Path(values[name]).is_absolute() and '..' not in Path(values[name]).parts and values[name] != '/',
                f'Use an absolute, dedicated path: {name}')
    require(re.fullmatch(r'[A-Za-z0-9_-]+:[A-Za-z0-9_/-]+', values['BACKUP_REMOTE']) and
            '..' not in values['BACKUP_REMOTE'].split('/'), 'Invalid backup remote')
    if not dry:
        require(not any('{{' in v for v in values.values()), 'Replace all environment placeholders')
        require(re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?', values['DOMAIN']) and
                '.' in values['DOMAIN'] and not values['DOMAIN'].endswith('example.com'), 'Set your domain')
        require(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', values['TLS_EMAIL']) and
                not values['TLS_EMAIL'].endswith('@example.com'), 'Set TLS_EMAIL')
        require(re.fullmatch(r'[A-Za-z0-9_-]{1,64}', values['N8N_USER']), 'Invalid proxy username')
        require(re.fullmatch(r'\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}', values['N8N_PASS']), 'N8N_PASS must be a bcrypt hash')
        require(re.fullmatch(r'[a-fA-F0-9]{64}', values['N8N_ENCRYPTION_KEY']), 'Use a 64-character hexadecimal encryption key')
        for name in ('N8N_IMAGE', 'CADDY_IMAGE'):
            require(re.fullmatch(r'[a-zA-Z0-9./_:@-]+', values[name]) and ':' in values[name] and
                    not values[name].endswith(':latest'), f'Pin {name} to a version or digest')
        url = values['ALERT_WEBHOOK_URL']
        require(not url or (url.startswith('https://') and not any(c.isspace() for c in url)), 'Alert URL must use HTTPS')
    return values


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def private_directory(path):
    require(not path.is_symlink(), 'Private directory cannot be a symlink')
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(path.stat().st_mode & 0o077 == 0, 'Private directory must have permissions 700')


@contextlib.contextmanager
def lock(directory):
    private_directory(directory)
    fd = os.open(directory / '.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise OpsError('Another operation holds the lock; try later') from exc
        yield


def remote(env):
    path = Path(env['BACKUP_RCLONE_CONFIG'])
    private_file(path)
    config = configparser.ConfigParser(interpolation=None)
    config.read(path)
    name = env['BACKUP_REMOTE'].split(':', 1)[0]
    require(config.has_section(name), 'Backup remote missing in rclone config')
    profile = config[name]
    require(profile.get('type') == 'crypt', 'Backup remote must be rclone crypt')
    require(profile.get('filename_encryption', 'standard') == 'standard', 'Enable standard filename encryption')
    require(profile.get('directory_name_encryption', 'true') == 'true', 'Enable directory name encryption')
    require(profile.get('no_data_encryption', 'false') == 'false' and profile.get('password'), 'Enable data encryption')
    destination = env['BACKUP_REMOTE'].rstrip('/') + '/' + env['COMPOSE_PROJECT_NAME']
    command = ['rclone', '--config', str(path), '--retries', '2', '--low-level-retries', '2',
               '--contimeout', '15s', '--timeout', '60s']
    return command, destination


def docker(env):
    require(not os.environ.get('DOCKER_HOST') and not os.environ.get('DOCKER_CONTEXT'), 'Use the local default Docker context')
    endpoint = run(['docker', 'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'])
    require(endpoint == 'unix:///var/run/docker.sock', 'Only rootful local Docker is supported')
    return ['docker', 'compose', '--project-name', env['COMPOSE_PROJECT_NAME'],
            '--env-file', str(env_file), '-f', str(ROOT / 'compose/docker-compose.yml')]


def volume(env, *, restore=False):
    compose = docker(env)
    name = env['COMPOSE_PROJECT_NAME'] + '_n8n_data'
    if restore:
        require(not run(['docker', 'ps', '-aq', '--filter', 'volume=' + name]),
                'Restore requires a fresh volume without attached containers, including stopped containers')
        run(['docker', 'volume', 'create', name])
    else:
        container = run(compose + ['ps', '-aq', 'n8n'])
        require(container and '\n' not in container, 'Expected exactly one n8n container')
        info = json.loads(run(['docker', 'inspect', container]))[0]
        require(info['Config']['Image'] == env['N8N_IMAGE'], 'Running n8n image differs from the configured restore image')
        actual = dict(item.split('=', 1) for item in info['Config']['Env'] if '=' in item)
        for key, value in {'DB_TYPE': 'sqlite', 'N8N_DEFAULT_BINARY_DATA_MODE': 'database',
                           'N8N_EXECUTION_DATA_STORAGE_MODE': 'database',
                           'N8N_ENCRYPTION_KEY': env['N8N_ENCRYPTION_KEY']}.items():
            require(actual.get(key) == value, 'Container storage configuration or encryption key differs from this backup contract')
        require(any(m.get('Name') == name and m.get('Destination') == '/home/node/.n8n'
                    for m in info['Mounts']), 'Container does not use the expected named volume')
    path = Path(run(['docker', 'volume', 'inspect', name, '--format', '{{.Mountpoint}}']))
    require(path.is_absolute() and path.is_dir() and not path.is_symlink(), 'Invalid Docker volume mountpoint')
    return path


def static_files(source):
    files = []
    require(source.is_dir() and not source.is_symlink(), 'Expected a data directory')
    for path in sorted(source.rglob('*')):
        require(not path.is_symlink(), 'Symlinks in application data are unsupported')
        rel = path.relative_to(source)
        if path.is_dir():
            continue
        require(path.is_file(), 'Special files in application data are unsupported')
        if rel.parts[0] in ('storage', 'binaryData'):
            raise OpsError('Filesystem payloads found; migrate to database storage before using online backup')
        if len(rel.parts) == 1 and (rel.name in ('database.sqlite', 'database.sqlite-wal', 'database.sqlite-shm', 'crash.journal')
                                   or re.fullmatch(r'n8nEventLog(?:-\d+)?\.log', rel.name)):
            continue
        files.append(rel)
    return files


def snapshot(source, target):
    target.mkdir(mode=0o700)
    require((source / 'database.sqlite').is_file(), 'SQLite database missing')
    files = static_files(source)
    before = {str(rel): digest(source / rel) for rel in files}
    for rel in files:
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / rel, dest)
    started = time.monotonic()
    def progress(_status, _remaining, _total):
        require(time.monotonic() - started < 120, 'Online SQLite snapshot exceeded 120 seconds')
    with contextlib.closing(sqlite3.connect((source / 'database.sqlite').as_uri() + '?mode=ro', uri=True, timeout=5)) as src:
        with contextlib.closing(sqlite3.connect(target / 'database.sqlite')) as dst:
            src.backup(dst, pages=256, progress=progress, sleep=0.05)
            require(dst.execute('PRAGMA quick_check').fetchall() == [('ok',)], 'Snapshot failed SQLite quick_check')
    after = {str(rel): digest(source / rel) for rel in static_files(source)}
    require(before == after, 'Application static files changed during backup; retry later')
    require(all(digest(target / rel) == sha for rel, sha in before.items()), 'Static copy validation failed')


def package(source, staging, env):
    payload = staging / 'payload'
    payload.mkdir()
    snapshot(source, payload / 'data')
    config = payload / 'config'
    config.mkdir()
    shutil.copyfile(env_file, config / '.env')
    for name in ('docker-compose.yml', 'Caddyfile'):
        shutil.copyfile(ROOT / 'compose' / name, config / name)
    require(environment(config / '.env') == env, 'Environment changed during snapshot')
    manifest = {'schema': 1, 'project': env['COMPOSE_PROJECT_NAME'],
                'created_at': datetime.now(timezone.utc).isoformat(),
                'files': {str(p.relative_to(payload)): digest(p) for p in sorted(payload.rglob('*')) if p.is_file()}}
    (payload / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    name = 'ops-kit-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:12] + '.tar.gz'
    archive = staging / name
    with tarfile.open(archive, 'w:gz') as tar:
        for path in sorted(payload.rglob('*')):
            if path.is_file():
                tar.add(path, arcname=str(path.relative_to(payload)), recursive=False)
    return archive


def unpack(archive, dest, env):
    dest.mkdir(mode=0o700)
    with tarfile.open(archive, 'r:gz') as tar:
        members = tar.getmembers()
        names = [m.name for m in members]
        require(len(names) == len(set(names)) and len(names) <= 100000, 'Duplicate or excessive archive members')
        require(sum(m.size for m in members) <= 64 * 1024**3, 'Archive exceeds 64 GiB restore limit')
        for member in members:
            name = Path(member.name)
            require(member.isfile() and not name.is_absolute() and '..' not in name.parts and
                    (member.name == 'manifest.json' or name.parts[0] in ('data', 'config')), 'Unsafe archive member')
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as src, target.open('xb') as out:
                shutil.copyfileobj(src, out)
    manifest = json.loads((dest / 'manifest.json').read_text())
    require(manifest.get('schema') == 1 and manifest.get('project') == env['COMPOSE_PROJECT_NAME'], 'Backup project/schema mismatch')
    actual = {str(p.relative_to(dest)): digest(p) for p in dest.rglob('*') if p.is_file() and p != dest / 'manifest.json'}
    require(actual == manifest['files'], 'Archive content checksum mismatch')
    require(set(p.name for p in (dest / 'config').iterdir()) == {'.env', 'Caddyfile', 'docker-compose.yml'}, 'Invalid backup configuration')
    restored = environment(dest / 'config/.env')
    require(restored['N8N_ENCRYPTION_KEY'] == env['N8N_ENCRYPTION_KEY'], 'Restore requires the original N8N_ENCRYPTION_KEY')
    with contextlib.closing(sqlite3.connect((dest / 'data/database.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
        require(db.execute('PRAGMA quick_check').fetchall() == [('ok',)], 'Restored SQLite integrity check failed')
    return dest


def backup(args, env):
    if args.dry_run:
        print('PLAN: online SQLite snapshot + stable config -> tar -> rclone crypt -> read-back verification -> scoped retention')
        return
    rc, dest = remote(env)
    work = Path(env['BACKUP_WORK_DIR'])
    with lock(work), tempfile.TemporaryDirectory(prefix='backup-', dir=work) as temporary:
        staging = Path(temporary)
        source = args.fixture_dir.absolute() if args.fixture_dir else volume(env)
        archive = package(source, staging, env)
        run(rc + ['copyto', str(archive), dest + '/' + archive.name], timeout=1800)
        verified = staging / 'readback.tar.gz'
        run(rc + ['copyto', dest + '/' + archive.name, str(verified)], timeout=1800)
        require(digest(archive) == digest(verified), 'Remote read-back mismatch; retention was not run')
        unpack(verified, staging / 'verified', env)
        names = run(rc + ['lsf', dest, '--files-only', '--max-depth', '1']).splitlines()
        names = sorted(n for n in names if ARCHIVE.fullmatch(n) and n != archive.name)
        # Always keep this verified upload, even if the host clock moved backwards.
        remove_count = max(0, len(names) + 1 - int(env['BACKUP_KEEP']))
        for name in names[:remove_count]:
            run(rc + ['deletefile', dest + '/' + name])
        print('BACKUP_OK ' + archive.name)


def tree_hashes(path):
    if not path.exists():
        return {}
    require(path.is_dir() and not path.is_symlink(), 'Restore destination must be a real directory')
    for p in path.rglob('*'):
        require(not p.is_symlink() and (p.is_dir() or p.is_file()), 'Unsafe restore destination')
    return {str(p.relative_to(path)): digest(p) for p in path.rglob('*') if p.is_file()}


def restore(args, env):
    require(args.archive and ARCHIVE.fullmatch(args.archive), 'Provide the exact BACKUP_OK archive filename')
    require(args.config_out is not None, 'Specify a new --config-out directory for restored deployment files')
    if args.dry_run:
        print('PLAN: rclone crypt download -> safe archive and checksum checks -> fresh unattached volume + config directory; no start')
        return
    rc, dest = remote(env)
    work = Path(env['BACKUP_WORK_DIR'])
    with lock(work), tempfile.TemporaryDirectory(prefix='restore-', dir=work) as temporary:
        staging = Path(temporary)
        archive = staging / args.archive
        run(rc + ['copyto', dest + '/' + args.archive, str(archive)], timeout=1800)
        payload = unpack(archive, staging / 'payload', env)
        target = args.fixture_dir.absolute() if args.fixture_dir else volume(env, restore=True)
        config_out = args.config_out.absolute()
        require(target != config_out and target not in config_out.parents and config_out not in target.parents,
                'Data and configuration destinations must be separate')
        pairs = [(payload / 'data', target), (payload / 'config', config_out)]
        for source, output in pairs:
            hashes = tree_hashes(output)
            require(not hashes or hashes == tree_hashes(source), 'Destination contains different data; nothing overwritten')
        changed = False
        for source, output in pairs:
            if tree_hashes(output) == tree_hashes(source):
                continue
            output.mkdir(parents=True, exist_ok=True, mode=0o700)
            for p in sorted(source.rglob('*')):
                q = output / p.relative_to(source)
                if p.is_dir():
                    q.mkdir(exist_ok=True, mode=0o700)
                else:
                    shutil.copyfile(p, q)
                    q.chmod(0o600)
            require(tree_hashes(output) == tree_hashes(source), 'Restore verification failed')
            changed = True
        if not args.fixture_dir:
            for p in [target, *target.rglob('*')]:
                os.chown(p, 1000, 1000)
        print('RESTORE_OK changes=' + str(int(changed)) + '; services remain stopped')


def send_alert(env, text):
    url = env['ALERT_WEBHOOK_URL']
    if not url:
        return
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *_args, **_kwargs):
            return None
    request = urllib.request.Request(url, data=json.dumps({'text': text}).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=10) as response:
            require(200 <= response.status < 300, 'Alert rejected')
    except Exception as exc:
        raise OpsError('Alert delivery failed; URL and response redacted') from exc


def watchdog(args, env):
    if args.dry_run:
        print('PLAN: readiness check -> consecutive-failure threshold -> cooldown -> restart running n8n only -> optional HTTPS alert')
        return
    state_dir = Path(env['WATCHDOG_STATE_DIR'])
    with lock(state_dir):
        state_file = state_dir / (env['COMPOSE_PROJECT_NAME'] + '.json')
        state = json.loads(state_file.read_text()) if state_file.exists() else {'failures': 0, 'last_restart': 0}
        now = time.time()
        compose = None
        if args.fixture_dir:
            health = (args.fixture_dir / 'health.txt').read_text().strip()
            require(health in ('healthy', 'unhealthy', 'stopped', 'starting'), 'Invalid fixture health')
        else:
            compose = docker(env)
            container = run(compose + ['ps', '-aq', 'n8n'])
            if not container:
                health = 'stopped'
            else:
                info = json.loads(run(['docker', 'inspect', container]))[0]['State']
                health = 'stopped' if not info['Running'] else info.get('Health', {}).get('Status', 'starting')
                if health != 'stopped' and health != 'starting':
                    try:
                        run(compose + ['exec', '-T', 'n8n', 'node', '-e',
                            "fetch('http://127.0.0.1:5678/healthz/readiness',{signal:AbortSignal.timeout(3000)}).then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"], timeout=10)
                        health = 'healthy'
                    except OpsError:
                        health = 'unhealthy'
        action = 'none'
        if health in ('healthy', 'stopped', 'starting'):
            state['failures'] = 0
        else:
            state['failures'] += 1
            if state['failures'] >= int(env['WATCHDOG_FAILURES']) and now - state['last_restart'] >= int(env['WATCHDOG_COOLDOWN']):
                # Persist the attempt before restart, so failure/crash cannot create a restart storm.
                state['last_restart'] = now
                action = 'restart'
        temp = state_file.with_suffix('.tmp')
        temp.write_text(json.dumps(state) + '\n')
        temp.replace(state_file)
        if action == 'restart':
            if args.fixture_dir:
                with (args.fixture_dir / 'restarts.log').open('a') as log:
                    log.write('restart n8n\n')
            else:
                try:
                    run(compose + ['restart', '--no-deps', 'n8n'])
                except OpsError:
                    send_alert(env, 'ops-kit: n8n restart failed; operator action required.')
                    raise
                send_alert(env, 'ops-kit: n8n readiness failed repeatedly; restart requested. Check health and logs.')
        print(f'WATCHDOG health={health} action={action} failures={state["failures"]}')


def main():
    global env_file
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('backup', 'restore', 'watchdog', 'check-env'))
    parser.add_argument('--env', type=Path, default=ROOT / 'compose/.env')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--fixture-dir', type=Path, help='Local test data only; never contacts Docker')
    parser.add_argument('--archive')
    parser.add_argument('--config-out', type=Path)
    args = parser.parse_args()
    env_file = args.env.absolute()
    env = environment(env_file, args.dry_run)
    if args.operation == 'check-env':
        print('ENV_OK' if not args.dry_run else 'ENV_TEMPLATE_OK (secrets not validated)')
    else:
        {'backup': backup, 'restore': restore, 'watchdog': watchdog}[args.operation](args, env)


if __name__ == '__main__':
    try:
        main()
    except (OpsError, OSError, ValueError, sqlite3.Error, tarfile.TarError, configparser.Error, KeyError) as error:
        if isinstance(error, OpsError):
            print('ERROR: ' + str(error), file=sys.stderr)
        else:
            print('ERROR: operation failed; check configuration, permissions and available space. Details suppressed for privacy.', file=sys.stderr)
        sys.exit(1)
