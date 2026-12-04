"""Exercise the actual upgrade ZIP preparation function without device services."""
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
import zipfile


SCRIPT = Path(__file__).resolve().parents[1] / 'script' / 'upgrade.sh'


class UpgradeZipPermissionsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        script = SCRIPT.read_text()
        self.function = script.split('prepare_zip() {', 1)[1].split(
            '# 先完整复制到与目标同级的临时目录', 1
        )[0]

    def prepare(self, entries, label='app'):
        archive = self.root / 'package.zip'
        with zipfile.ZipFile(archive, 'w') as package:
            for name, mode in entries:
                item = zipfile.ZipInfo(name)
                item.create_system = 3
                item.external_attr = mode << 16
                package.writestr(item, b'test payload')
        command = (
            'set -eu\n'
            'UPGRADE_DIR="$1"\n'
            'declare -a PREPARED_DIRS=()\n'
            'log() { printf "%s\\n" "$*" >&2; }\n'
            'prepare_zip() {' + self.function + '\n'
            'prepare_zip "$2" "$3" result\n'
            'printf "%s\\n" "$result"\n'
        )
        result = subprocess.run(
            ['bash', '-c', command, 'zip-test', str(self.root), str(archive), label],
            capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'),
        )
        return result, Path(result.stdout.strip()) if result.returncode == 0 else None

    def assert_app_permissions(self, prefix):
        result, folder = self.prepare([
            (prefix + 'main.pyc', stat.S_IFREG | 0o644),
            (prefix + 'bin/modbus_tee_identity', stat.S_IFREG | 0o644),
            (prefix + 'bin/crypto_ta_client', stat.S_IFREG | 0o644),
            (prefix + 'bin/other-file', stat.S_IFREG | 0o644),
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ('modbus_tee_identity', 'crypto_ta_client'):
            self.assertEqual(stat.S_IMODE((folder / 'bin' / name).stat().st_mode), 0o755)
        for name in ('main.pyc', 'bin/other-file'):
            self.assertEqual((folder / name).stat().st_mode & 0o111, 0)

    def test_flat_app_restores_only_known_executables(self):
        self.assert_app_permissions('')

    def test_wrapped_app_restores_only_known_executables(self):
        self.assert_app_permissions('app/')

    def test_older_app_without_helpers_still_prepares(self):
        result, folder = self.prepare([('app/main.pyc', stat.S_IFREG | 0o644)])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((folder / 'bin').exists())

    def test_frontend_does_not_gain_execute_permissions(self):
        result, folder = self.prepare([
            ('dist/index.html', stat.S_IFREG | 0o644),
            ('dist/bin/modbus_tee_identity', stat.S_IFREG | 0o644),
        ], label='dist')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((folder / 'bin/modbus_tee_identity').stat().st_mode & 0o111, 0)

    def test_helper_directory_rejects_preparation(self):
        result, _ = self.prepare([
            ('app/main.pyc', stat.S_IFREG | 0o644),
            ('app/bin/modbus_tee_identity/', stat.S_IFDIR | 0o755),
        ])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('辅助程序不是普通文件', result.stderr)

    def test_archive_symlink_is_still_rejected(self):
        result, _ = self.prepare([
            ('app/main.pyc', stat.S_IFREG | 0o644),
            ('app/bin/modbus_tee_identity', stat.S_IFLNK | 0o777),
        ])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ZIP包含符号链接', result.stderr)

    def test_archive_traversal_is_still_rejected(self):
        result, _ = self.prepare([('../escape', stat.S_IFREG | 0o644)])
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / 'escape').exists())


if __name__ == '__main__':
    unittest.main()
