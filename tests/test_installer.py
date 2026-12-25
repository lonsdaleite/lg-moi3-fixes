"""Exercise the shared installer on private files, without root, systemd or remounts."""
import itertools
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
import installer as app
import build

NAMES = ('simplenav', 'carplay')


class Installer(unittest.TestCase):
    def stub(self, obj, attr, value):
        p = patch.object(obj, attr, value)
        p.start()
        self.addCleanup(p.stop)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.usb = self.base / 'MOI3-FIXES'
        self.usb.mkdir()
        self.paths = {}
        self.images = {}
        for name, spec in app.PATCHES:
            self.paths[name] = self.base / 'smartlink' / name / name
            self.paths[name].parent.mkdir(parents=True)
            if 'MOI3_STOCK' in os.environ:
                data = (Path(os.environ['MOI3_STOCK']) / name / name).read_bytes()
                self.assertEqual(app.sha(data), spec.STOCK)
                fixed, _ = app.transform(data, spec, True)
            else:
                # Small fixtures retain the real patch offsets and original bytes.
                old = bytearray(max(off + len(a) for off, a, b in spec.changes()))
                new = old.copy()
                for off, a, b in spec.changes():
                    old[off:off+len(a)], new[off:off+len(b)] = a, b
                data, fixed = bytes(old), bytes(new)
                self.stub(spec, 'STOCK', app.sha(data))
                self.stub(spec, 'FIXED', app.sha(fixed))
            self.images[name] = {'factory': data, 'fixed': fixed, 'unknown': b'foreign/' + name.encode()}
            self.assertEqual(app.transform(fixed, spec, False)[0], data)
        self.mode = 'ro'
        self.mounts = []
        self.busy = set()
        self.trials = []
        self.counters = []
        self.stub(app, 'MOUNT', str(self.base))
        self.stub(app, 'COUNTER', str(self.base / 'counter'))
        self.stub(app, 'log', lambda *_: None)
        self.stub(app, 'mount_state', lambda *args: self.mode)
        self.stub(app, 'command', self.command)
        self.stub(app, 'trial', self.trials.append)
        self.stub(app, 'prepare_counter', lambda: self.counters.append(True))
        self.stub(app, 'check_idle', self.idle)
        identity = app.identity
        def as_root(s):
            fields = list(s)
            fields[4:6] = [0, 0]
            return identity(os.stat_result(fields))
        self.stub(app, 'identity', as_root)

    def command(self, args, *unused):
        if args[0] == 'mount':
            self.mode = 'rw' if 'rw' in args[2].split(',') else 'ro'
            self.mounts.append(self.mode)
        elif args[0] == 'chsmack':
            label = Path(args[1]).name + '::app'
            return 'access="%s" execute="%s"' % (label, label)
        elif args != ['sync']:
            raise AssertionError(args)

    def idle(self, name, path):
        if name in self.busy:
            raise app.Stop('active')

    def put(self, *states):
        self.counters.clear()
        self.trials.clear()
        self.mounts.clear()
        for n, state in zip(NAMES, states):
            p = self.paths[n]
            if state is None:
                if p.exists():
                    p.unlink()
                continue
            p.write_bytes(self.images[n][state])
            p.chmod(0o755)

    def act(self, line):
        (self.usb / 'action.txt').write_text(line + '\n')
        return app.main(str(self.usb))

    def test_matrix(self):
        for action, left, right in itertools.product(('install', 'restore', 'read'),
                *[('factory', 'fixed', 'unknown', None)] * 2):
            with self.subTest(action=action, simplenav=left, carplay=right):
                self.put(left, right)
                report, rc = self.act(action)
                self.assertEqual(rc, 0, report)
                writes = 0
                for n, initial in zip(NAMES, (left, right)):
                    expected = initial
                    if initial is None:
                        self.assertFalse(self.paths[n].exists())
                        self.assertIn(n + ': SKIPPED missing', report)
                        continue
                    if initial == 'unknown':
                        self.assertIn(n + ': SKIPPED unknown', report)
                    elif action != 'read':
                        expected = 'fixed' if action == 'install' else 'factory'
                        writes += expected != initial
                    self.assertEqual(app.sha(self.paths[n].read_bytes()), app.sha(self.images[n][expected]))
                self.assertEqual(self.mounts, ['rw', 'ro'] * writes)
                self.assertEqual(len(self.counters), int(action == 'install' and left == 'factory'))
                self.assertEqual(len(self.trials), 2 * len(self.counters))

    def test_partial_and_damaged_are_unknown(self):
        for action in ('install', 'restore'):
            self.put('fixed', 'fixed')
            for name, spec in app.PATCHES:
                data = bytearray(self.paths[name].read_bytes())
                off, old, new = spec.changes()[0]
                data[off:off+len(old)] = old
                self.paths[name].write_bytes(data)
            before = [p.read_bytes() for p in self.paths.values()]
            report, rc = self.act(action)
            self.assertEqual(report.count('SKIPPED unknown'), 2)
            self.assertFalse(self.mounts)
            self.assertFalse(self.counters)
            self.assertEqual(before, [p.read_bytes() for p in self.paths.values()])

    def test_only_one_and_no_backup_required_for_restore(self):
        self.put('fixed', 'fixed')
        report, rc = self.act('restore carplay')
        self.assertEqual(rc, 0, report)
        self.assertIn('simplenav: NOT SELECTED', report)
        self.assertEqual(self.paths['simplenav'].read_bytes(), self.images['simplenav']['fixed'])
        self.assertEqual(self.paths['carplay'].read_bytes(), self.images['carplay']['factory'])
        self.assertFalse(list(self.usb.glob('*.factory')))

    def test_invalid_action(self):
        self.put('factory', 'factory')
        for action in ('', 'restore-full', 'install missing', 'install all carplay', 'restore;'):
            with self.assertRaises(app.Stop):
                self.act(action)
        self.assertFalse(self.mounts)

    def test_busy_first(self):
        self.put('factory', 'factory')
        self.busy.add('simplenav')
        result, rc = self.act('install')
        self.assertEqual(rc, 1)
        self.assertIn('simplenav: FAILED', result)
        self.assertIn('carplay: INSTALLED', result)

    def test_bad_backup_second(self):
        self.put('factory', 'factory')
        path = self.usb / ('carplay-' + app.carplay.STOCK + '.factory')
        path.write_bytes(b'bad')
        report, rc = self.act('install')
        self.assertEqual(rc, 1)
        self.assertIn('simplenav: INSTALLED', report)
        self.assertIn('carplay: FAILED', report)
        self.assertEqual(path.read_bytes(), b'bad')
        self.assertEqual(self.paths['carplay'].read_bytes(), self.images['carplay']['factory'])

    def test_reject_symlink(self):
        self.put(None, 'factory')
        self.paths['simplenav'].symlink_to(self.paths['carplay'])
        report, rc = self.act('install simplenav')
        self.assertEqual(rc, 1)
        self.assertIn('FAILED', report)
        self.assertFalse(self.mounts)

    def test_changed_after_check(self):
        self.put('factory', 'factory')
        def race(name, path):
            if self.mode == 'rw' and name == 'simplenav':
                with open(path, 'r+b') as f:
                    f.write(b'bad')
        self.stub(app, 'check_idle', race)
        result, rc = self.act('install')
        self.assertIn('Source changed', result)
        self.assertTrue(self.paths['simplenav'].read_bytes().startswith(b'bad'))
        self.assertIn('carplay: INSTALLED', result)
        self.assertEqual(self.mode, 'ro')

    def test_transaction_failure(self):
        original = app.write_parts
        for action, state in [('install', 'factory'), ('restore', 'fixed')]:
            for fault in ('raise', 'corrupt', 'unrecoverable'):
                self.put(state, state)
                calls = []
                def inject(f, edits):
                    calls.append(True)
                    if len(calls) == 1 or fault == 'unrecoverable':
                        f.seek(edits[0][0])
                        f.write(b'!')
                        if fault != 'corrupt':
                            raise IOError('synthetic failure')
                    else:
                        original(f, edits)
                with patch.object(app, 'write_parts', inject):
                    report, rc = self.act(action)
                self.assertEqual(rc, 1)
                self.assertEqual(self.mode, 'ro')
                if fault == 'unrecoverable':
                    self.assertIn('DANGER', report)
                    self.assertIn('carplay: NOT RUN', report)
                else:
                    self.assertIn('restored and verified', report)
                    self.assertEqual(self.paths['simplenav'].read_bytes(), self.images['simplenav'][state])
                    self.assertIn('carplay: ' + ('INSTALLED' if action == 'install' else 'RESTORED'), report)

    def test_mount_failure(self):
        self.put('factory', 'factory')
        def stuck(mode):
            self.mode = 'rw'
            if mode == 'ro':
                raise app.Stop('stuck')
        self.stub(app, 'remount', stuck)
        report, rc = self.act('install')
        self.assertEqual(rc, 1)
        self.assertIn('DANGER', report)
        self.assertIn('carplay: NOT RUN', report)

    def test_counter_failure(self):
        self.put('factory', 'factory')
        with patch.object(app, 'prepare_counter', side_effect=OSError('full')):
            report, rc = self.act('install')
        self.assertIn('WARNING counter', report)
        self.assertIn('carplay: INSTALLED', report)
        self.assertEqual(len(list(self.usb.glob('*.factory'))), 2)


class Bundle(unittest.TestCase):
    def test_bundle(self):
        if 'MOI3_ZIP' not in os.environ:
            self.skipTest('Set MOI3_ZIP for real USB carrier tests')
        archive = os.environ['MOI3_ZIP']
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for action in ('install', 'read', 'restore'):
                dest = root / action
                manifest = build.build(archive, dest, action)
                with self.assertRaises(FileExistsError):
                    build.build(archive, dest, action)
                files = {f.relative_to(dest).as_posix(): app.digest(str(f)) for f in dest.rglob('*') if f.is_file()}
                self.assertEqual(files, {l[66:]:l[:64] for l in manifest.read_text().splitlines()})
                self.assertEqual(len(files), 12)
                entry = (dest / 'fix_hw_partnumber.sh').read_text()
                subprocess.run(['sh', '-n', dest / 'fix_hw_partnumber.sh'], check=True)
                for module in ('simplenav', 'carplay', 'installer'):
                    self.assertIn(files['MOI3-FIXES/' + module + '.py'], entry)
                self.assertEqual((dest / 'MOI3-FIXES/action.txt').read_text().strip(), action)
            with ZipFile(root/'bad.zip', 'w') as z:
                z.writestr((ROOT/'carrier.sha256').read_text().splitlines()[0][66:], b'bad')
            with self.assertRaises(ValueError):
                build.build(root/'bad.zip', root/'bad', 'install')
            self.assertFalse((root/'bad').exists())


if __name__ == '__main__':
    unittest.main()
