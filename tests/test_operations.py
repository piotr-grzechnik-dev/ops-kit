"""Offline integration: real rclone crypt, WAL SQLite, Bash entry points."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('ops', ROOT / 'scripts/ops.py')
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.data = self.base / 'source'
        self.data.mkdir()
        self.db = sqlite3.connect(self.data / 'database.sqlite')
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE invoice (id INTEGER PRIMARY KEY, label TEXT, payload BLOB)')
        self.db.execute('INSERT INTO invoice VALUES (1, ?, ?)', ('Zażółć gęślą', b'\x00\x01attachment'))
        self.db.commit()
        (self.data / 'config').write_text(json.dumps({'test': 'synthetic settings'}))
        (self.data / 'assets').mkdir()
        (self.data / 'assets/etykieta.txt').write_text('Dane testowe')
        self.envfile = self.base / '.env'
        text = (ROOT / 'compose/.env.example').read_text()
        replacements = {
            'DOMAIN': 'automation.test', 'TLS_EMAIL': 'operator@automation.test',
            # Syntactically valid, deliberately unusable hash; no test starts Caddy.
            'N8N_PASS': "'$2b$12$" + '.' * 53 + "'",
            'N8N_ENCRYPTION_KEY': os.urandom(32).hex(),
            'BACKUP_RCLONE_CONFIG': str(self.base / 'rclone.conf'),
            'BACKUP_WORK_DIR': str(self.base / 'work'),
            'WATCHDOG_STATE_DIR': str(self.base / 'watchdog'),
            'BACKUP_KEEP': '2', 'BACKUP_REMOTE': 'encrypted:archives',
        }
        self.envfile.write_text('\n'.join(k + '=' + replacements[k] if '=' in line and
                               (k := line.partition('=')[0]) in replacements else line for line in text.splitlines()) + '\n')
        self.envfile.chmod(0o600)
        self.env = ops.environment(self.envfile)
        ops.env_file = self.envfile
        self.remote_dir = self.base / 'remote'
        require_rclone = shutil.which('rclone')
        self.assertIsNotNone(require_rclone, 'Install rclone to run the real encrypted roundtrip test')
        password = subprocess.run(['rclone', 'obscure', '-'], input=os.urandom(32).hex(),
                                  text=True, capture_output=True, check=True).stdout.strip()
        (self.base / 'rclone.conf').write_text('[encrypted]\ntype = crypt\nremote = ' + str(self.remote_dir) +
                                             '\npassword = ' + password + '\nfilename_encryption = standard\n')
        (self.base / 'rclone.conf').chmod(0o600)

    def cli(self, name, *args, success=True):
        result = subprocess.run(['bash', str(ROOT / 'scripts' / (name + '.sh')), '--env', str(self.envfile), *map(str, args)],
                                text=True, capture_output=True)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
        return result

    def backup(self):
        return self.cli('backup', '--fixture-dir', self.data).stdout.split('BACKUP_OK ')[1].strip()

    def remote_names(self):
        rc, dest = ops.remote(self.env)
        return ops.run(rc + ['lsf', dest, '--files-only']).splitlines()

    def test_encrypted_backup_restore_roundtrip_and_repeat(self):
        name = self.backup()
        encrypted = list(self.remote_dir.rglob('*'))
        self.assertTrue(any(p.is_file() for p in encrypted))
        self.assertFalse(any(name in p.name for p in encrypted))
        for path in encrypted:
            if path.is_file():
                self.assertNotIn(b'attachment', path.read_bytes())
                self.assertTrue(path.read_bytes().startswith(b'RCLONE'))
        target = self.base / 'restored'
        config = self.base / 'restored-config'
        args = ('--fixture-dir', target, '--config-out', config, '--archive', name)
        self.assertIn('changes=1', self.cli('restore', *args).stdout)
        with contextlib.closing(sqlite3.connect((target / 'database.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
            self.assertEqual(db.execute('SELECT * FROM invoice').fetchall(), [(1, 'Zażółć gęślą', b'\x00\x01attachment')])
        self.assertEqual(ops.tree_hashes(target)['config'], ops.tree_hashes(self.data)['config'])
        self.assertEqual(ops.environment(config / '.env')['N8N_ENCRYPTION_KEY'], self.env['N8N_ENCRYPTION_KEY'])
        before = (target / 'database.sqlite').stat().st_mtime_ns
        self.assertIn('changes=0', self.cli('restore', *args).stdout)
        self.assertEqual(before, (target / 'database.sqlite').stat().st_mtime_ns)
        (target / 'config').write_text('do not overwrite')
        self.cli('restore', *args, success=False)
        self.assertEqual((target / 'config').read_text(), 'do not overwrite')

    def test_retention_only_our_archives(self):
        first = self.backup()
        time.sleep(1.05)
        self.backup()
        rc, dest = ops.remote(self.env)
        note = self.base / 'note.txt'
        note.write_text('leave me alone')
        ops.run(rc + ['copyto', str(note), dest + '/note.txt'])
        time.sleep(1.05)
        last = self.backup()
        names = self.remote_names()
        self.assertNotIn(first, names)
        self.assertIn(last, names)
        self.assertIn('note.txt', names)
        self.assertEqual(len([n for n in names if ops.ARCHIVE.fullmatch(n)]), 2)

    def test_online_snapshot_while_writing_wal(self):
        stop = threading.Event()
        writes = []
        def writer():
            with contextlib.closing(sqlite3.connect(self.data / 'database.sqlite')) as db:
                while not stop.is_set():
                    db.execute('INSERT INTO invoice (label,payload) VALUES (?,?)', ('live', b'test'))
                    db.commit()
                    writes.append(1)
                    time.sleep(0.005)
        thread = threading.Thread(target=writer)
        thread.start()
        try:
            name = self.backup()
            self.assertTrue(name)
            self.assertGreater(len(writes), 1)
        finally:
            stop.set()
            thread.join()

    def test_dry_runs_make_no_changes(self):
        before = ops.tree_hashes(self.base)
        for name in ('backup', 'watchdog', 'check-env'):
            self.cli(name, '--dry-run')
        self.cli('restore', '--dry-run', '--archive', 'ops-kit-20261220T000000Z-012345abcdef.tar.gz',
                 '--config-out', self.base / 'unused')
        self.assertEqual(before, ops.tree_hashes(self.base))
        self.assertFalse(self.remote_dir.exists())

    def test_filesystem_binary_payload_rejected(self):
        directory = self.data / 'storage'
        directory.mkdir()
        (directory / 'attachment').write_text('live payload')
        result = self.cli('backup', '--fixture-dir', self.data, success=False)
        self.assertIn('Filesystem payloads', result.stderr)
        self.assertFalse(self.remote_dir.exists())

    def test_noncrypt_remote_rejected(self):
        config = self.base / 'rclone.conf'
        config.write_text('[encrypted]\ntype = local\n')
        result = self.cli('backup', '--fixture-dir', self.data, success=False)
        self.assertIn('must be rclone crypt', result.stderr)

    def test_running_image_must_match_restore_configuration(self):
        def fake_run(args, **_kwargs):
            if args[1:3] == ['context', 'inspect']:
                return 'unix:///var/run/docker.sock'
            if args[1] == 'compose':
                return 'test-container'
            if args[1] == 'inspect':
                return json.dumps([{'Config': {'Image': 'different-image:1'}}])
            self.fail('Unexpected Docker operation')
        with patch.dict(os.environ, {'DOCKER_HOST': '', 'DOCKER_CONTEXT': ''}), patch.object(ops, 'run', side_effect=fake_run):
            with self.assertRaisesRegex(ops.OpsError, 'image differs'):
                ops.volume(self.env)

    def test_unsafe_archive_rejected(self):
        archive = self.base / 'unsafe.tar.gz'
        for ordinal, (name, symlink) in enumerate([('../escape', False), ('data/link', True), ('/absolute', False)]):
            with self.subTest(name=name):
                with tarfile.open(archive, 'w:gz') as tar:
                    item = tarfile.TarInfo(name)
                    if symlink:
                        item.type = tarfile.SYMTYPE
                        item.linkname = '../escape'
                    tar.addfile(item, io.BytesIO(b''))
                with self.assertRaises(ops.OpsError):
                    ops.unpack(archive, self.base / ('unpack' + str(ordinal)), self.env)
        self.assertFalse((self.base.parent / 'escape').exists())

    def test_corrupted_download_does_not_restore(self):
        name = self.backup()
        rc, dest = ops.remote(self.env)
        bad = self.base / 'bad'
        bad.write_bytes(b'not an archive')
        ops.run(rc + ['copyto', str(bad), dest + '/' + name])
        target = self.base / 'target'
        self.cli('restore', '--fixture-dir', target, '--config-out', self.base / 'cfg', '--archive', name, success=False)
        self.assertFalse(target.exists())

    def test_environment_is_data_not_shell(self):
        self.envfile.write_text(self.envfile.read_text().replace('operator', '$(touch PWNED)'))
        self.cli('check-env', success=False)
        self.assertFalse((ROOT / 'PWNED').exists())

    def test_permissions_required(self):
        self.envfile.chmod(0o644)
        result = self.cli('check-env', success=False)
        self.assertIn('permissions', result.stderr)

    def test_wrong_key_never_restores_data(self):
        name = self.backup()
        self.envfile.write_text(self.envfile.read_text().replace(self.env['N8N_ENCRYPTION_KEY'], os.urandom(32).hex()))
        target = self.base / 'target'
        result = self.cli('restore', '--fixture-dir', target, '--config-out', self.base / 'cfg', '--archive', name, success=False)
        self.assertIn('original N8N_ENCRYPTION_KEY', result.stderr)
        self.assertFalse(target.exists())

    def test_static_config_change_rejects_snapshot(self):
        real_digest = ops.digest
        calls = []
        def changing_digest(path):
            if path == self.data / 'config':
                calls.append(path)
                if len(calls) == 2:
                    path.write_text('settings changed concurrently')
            return real_digest(path)
        with patch.object(ops, 'digest', side_effect=changing_digest):
            with self.assertRaisesRegex(ops.OpsError, 'changed during backup'):
                ops.snapshot(self.data, self.base / 'snapshot')

    def test_watchdog_threshold_cooldown_and_stopped(self):
        health = self.base / 'health.txt'
        health.write_text('unhealthy')
        for expected in ('none', 'none', 'restart', 'none'):
            result = self.cli('watchdog', '--fixture-dir', self.base)
            self.assertIn('action=' + expected, result.stdout)
        self.assertEqual((self.base / 'restarts.log').read_text(), 'restart n8n\n')
        for status in ('stopped', 'starting', 'healthy'):
            health.write_text(status)
            result = self.cli('watchdog', '--fixture-dir', self.base)
            self.assertIn('action=none failures=0', result.stdout)

    def test_alert_is_redacted_and_no_redirects(self):
        env = dict(self.env, ALERT_WEBHOOK_URL='https://alerts.example.test/private-token')
        with patch.object(ops.urllib.request, 'build_opener') as build:
            build.return_value.open.side_effect = OSError('private-token')
            with self.assertRaises(ops.OpsError) as error:
                ops.send_alert(env, 'health failed')
            self.assertNotIn('private-token', str(error.exception))
            request = build.return_value.open.call_args.args[0]
            self.assertEqual(json.loads(request.data), {'text': 'health failed'})
            self.assertFalse(hasattr(request, 'arguments'))

    def test_locks_release_after_failure(self):
        directory = self.base / 'locked'
        with ops.lock(directory):
            with self.assertRaises(ops.OpsError):
                with ops.lock(directory):
                    self.fail('double lock')
        with ops.lock(directory):
            pass


if __name__ == '__main__':
    unittest.main()
