"""Exercise the shared installer on private files, without root, systemd or remounts."""
import itertools
import os
from pathlib import Path
import struct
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


def fixture(index, changes):
    # Distinguish releases even when the actual changes are identical.
    original = bytearray(max(off + len(a) for off, a, b in changes))
    original[0] = index
    patched = original.copy()
    for off, a, b in changes:
        original[off:off+len(a)], patched[off:off+len(b)] = a, b
    return bytes(original), bytes(patched)


class Variants(unittest.TestCase):
    def test_hash_pairs(self):
        for name, spec in app.PATCHES:
            for variant in spec.VARIANTS:
                stock, fixed, changes = variant
                self.assertNotEqual(stock, fixed)
                for digest in (stock, fixed):
                    self.assertRegex(digest, r'^[0-9a-f]{64}$')
                    self.assertIs(app.select_variant(spec, digest), variant)
                self.assertTrue(changes)
                for off, a, b in changes:
                    self.assertEqual(len(a), len(b))
                    self.assertNotEqual(a, b)
            self.assertIsNone(app.select_variant(spec, '0' * 64))

    def test_altitude_divisors(self):
        for _, _, edits in app.carplay.VARIANTS:
            self.assertEqual(len(edits), 2)
            self.assertNotEqual(edits[0][0], edits[1][0])
            for offset, old, new in edits:
                self.assertEqual(offset % 8, 5)
                field = bytearray(struct.pack('<d', 100.0))
                self.assertEqual(field[5:7], old)
                field[5:7] = new
                self.assertEqual(struct.unpack('<d', field)[0], 1000.0)

    def test_guard_destinations(self):
        def signed(value, bits):
            sign = 1 << (bits - 1)
            return (value ^ sign) - sign

        original = None
        if 'MOI3_STOCK' in os.environ:
            original = (Path(os.environ['MOI3_STOCK']) / 'simplenav/simplenav').read_bytes()
        for factory_hash, _, edits in app.simplenav.VARIANTS:
            (start, padding, counter), (site, _, guard) = edits
            self.assertEqual(padding, bytes(len(counter)))
            self.assertEqual(start % 4, 0)
            self.assertLessEqual(start % 4096 + len(counter), 4096)
            count, branch = struct.unpack('<II', guard)
            self.assertEqual(count, 0xF94196A0)  # ldr x0, [x21, #0x328]
            self.assertEqual(branch & 0xFF00001F, 0xB4000000)  # cbz x0
            self.assertEqual(site + 4 + 4 * signed((branch >> 5) & 0x7FFFF, 19), start)
            last = counter.index(app.simplenav.PATH) - 4
            resume, = struct.unpack_from('<I', counter, last)
            self.assertEqual(resume >> 26, 5)  # b
            cleanup = start + last + 4 * signed(resume & 0x3FFFFFF, 26)
            self.assertIn(cleanup - site, (28, 32))
            if original is not None and app.sha(original) == factory_hash:
                # The first two instructions on the normal lock-release path.
                self.assertEqual(original[cleanup:cleanup+8], bytes.fromhex('e00318aa73420091'))
                self.assertEqual(original[site+8:site+16], bytes.fromhex('a08e41f9002040f9'))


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
        (self.usb / 'mute_guard.py').write_bytes(b'guard')
        (self.usb / 'menu_priority.py').write_bytes(b'menu')
        self.stub(app.launcher, 'HOOK', str(self.base / 'vw/hmiroot.sh'))
        self.paths = {}
        self.images = {}
        self.catalog = {name: spec.VARIANTS for name, spec in app.PATCHES}
        for name, spec in app.PATCHES:
            self.paths[name] = self.base / 'smartlink' / name / name
            self.paths[name].parent.mkdir(parents=True)
            if 'MOI3_STOCK' in os.environ:
                data = (Path(os.environ['MOI3_STOCK']) / name / name).read_bytes()
                variant = app.select_variant(spec, app.sha(data))
                self.assertIsNotNone(variant, name + ': unrecognized test binary')
                self.assertEqual(app.sha(data), variant[0])
            else:
                edits = spec.VARIANTS[0][2]
                data, expected = fixture(0, edits)
                variant = (app.sha(data), app.sha(expected), edits)
                self.stub(spec, 'VARIANTS', (variant,))
            fixed, _ = app.transform(data, variant, True)
            self.images[name] = {'factory': data, 'fixed': fixed, 'unknown': b'foreign/' + name.encode()}
            self.assertEqual(app.transform(fixed, variant, False)[0], data)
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

    def test_mixed_releases_and_backup_names(self):
        images = {}
        for name, spec in app.PATCHES:
            variants = []
            images[name] = []
            for index, (_, _, changes) in enumerate(self.catalog[name]):
                stock, fixed = fixture(index, changes)
                images[name].append((stock, fixed))
                variants.append((app.sha(stock), app.sha(fixed), changes))
            self.stub(spec, 'VARIANTS', variants)
        for pair in itertools.product(*[images[n] for n in NAMES]):
            self.put('factory', 'factory')
            for name, (stock, _) in zip(NAMES, pair):
                self.paths[name].write_bytes(stock)
            for action, idx in [('install', 1), ('restore', 0)]:
                report, rc = self.act(action)
                self.assertEqual(rc, 0, report)
                for name, expected in zip(NAMES, pair):
                    self.assertEqual(self.paths[name].read_bytes(), expected[idx])
        self.assertEqual(len(list(self.usb.glob('*.factory'))), sum(map(len, images.values())))

    def test_repeated_install_and_restore(self):
        self.put('factory', 'factory')
        for action, status in [('install', 'INSTALLED'), ('install', 'UNCHANGED fixed'),
                               ('restore', 'RESTORED'), ('restore', 'UNCHANGED factory')]:
            report, rc = self.act(action)
            self.assertEqual(rc, 0, report)
            for name in NAMES:
                self.assertIn(name + ': ' + status, report)
                key = 'fixed' if action == 'install' else 'factory'
                self.assertEqual(self.paths[name].read_bytes(), self.images[name][key])
                original = self.images[name]['factory']
                backup = self.usb / (name + '-' + app.sha(original) + '.factory')
                self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(self.mounts, ['rw', 'ro'] * 4)

    def test_ambiguous_file_is_never_written(self):
        self.put('factory', 'factory')
        self.stub(app.carplay, 'VARIANTS', app.carplay.VARIANTS * 2)
        report, rc = self.act('install carplay')
        self.assertIn('Ambiguous file hash', report)
        self.assertEqual(rc, 1)
        self.assertFalse(self.mounts)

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
                off, old, new = app.select_variant(spec, app.sha(data))[2][0]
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

    def test_reapply_carplay_after_library_update(self):
        self.put('fixed', 'fixed')
        exe = self.paths['carplay']
        library = self.base / 'lib64' / 'libAirPlay.so'
        library.parent.mkdir()
        library.write_bytes(b'original library')
        report, rc = self.act('restore carplay')
        self.assertEqual(rc, 0, report)
        self.assertEqual(exe.read_bytes(), self.images['carplay']['factory'])

        # The altitude patch targets the executable only. Library versions are independent.
        library.write_bytes(b'updated library')
        for action, state in [('install', 'fixed'), ('restore', 'factory')]:
            report, rc = self.act(action + ' carplay')
            self.assertEqual(rc, 0, report)
            self.assertEqual(exe.read_bytes(), self.images['carplay'][state])
            self.assertEqual(library.read_bytes(), b'updated library')
            self.assertEqual(self.paths['simplenav'].read_bytes(), self.images['simplenav']['fixed'])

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
        path = self.usb / ('carplay-' + app.sha(self.images['carplay']['factory']) + '.factory')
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
                self.assertEqual(len(files), 17)
                entry = (dest / 'fix_hw_partnumber.sh').read_text()
                subprocess.run(['sh', '-n', dest / 'fix_hw_partnumber.sh'], check=True)
                for module in build.MODULES:
                    self.assertIn(files['MOI3-FIXES/' + module + '.py'], entry)
                self.assertEqual((dest / 'MOI3-FIXES/action.txt').read_text().strip(), action)
            with ZipFile(root/'bad.zip', 'w') as z:
                z.writestr((ROOT/'carrier.sha256').read_text().splitlines()[0][66:], b'bad')
            with self.assertRaises(ValueError):
                build.build(root/'bad.zip', root/'bad', 'install')
            self.assertFalse((root/'bad').exists())


if __name__ == '__main__':
    unittest.main()
