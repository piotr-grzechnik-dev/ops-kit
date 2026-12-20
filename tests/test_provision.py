"""Exercise the Bash planner without touching host services."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ProvisionTests(unittest.TestCase):
    def test_planner_idempotency_and_repair(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            key = base / 'test-key'
            subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(key)], check=True)
            state = base / 'host'
            cmd = ['bash', str(ROOT / 'scripts/provision.sh'), '--ssh-key', str(key) + '.pub',
                   '--ssh-cidr', '192.0.2.0/24', '--simulate-root', str(state)]
            env = dict(os.environ, SSH_CONNECTION='')
            def run(*extra):
                return subprocess.run(cmd + list(extra), text=True, capture_output=True, env=env, check=True).stdout
            first = run('--dry-run')
            self.assertEqual(first, run('--dry-run'))
            self.assertFalse(state.exists())
            self.assertIn('install Docker Engine', first)
            self.assertIn('Changes:', run())
            before = {p.relative_to(state): p.stat().st_mtime_ns for p in state.rglob('*') if p.is_file()}
            self.assertIn('Changes: 0', run())
            self.assertIn('Changes: 0', run('--dry-run'))
            after = {p.relative_to(state): p.stat().st_mtime_ns for p in state.rglob('*') if p.is_file()}
            self.assertEqual(before, after)
            config = state / 'etc/ssh/sshd_config.d/00-ops-kit.conf'
            config.write_text('PasswordAuthentication yes\n')
            self.assertIn('write /etc/ssh/sshd_config.d/00-ops-kit.conf', run())
            self.assertIn('PasswordAuthentication no', config.read_text())
            config.chmod(0o666)
            self.assertIn('repair permissions', run())
            self.assertEqual(config.stat().st_mode & 0o777, 0o644)
            self.assertIn('Changes: 0', run())

    def test_missing_key_rejected(self):
        result = subprocess.run(['bash', str(ROOT / 'scripts/provision.sh'), '--dry-run'], capture_output=True)
        self.assertNotEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
