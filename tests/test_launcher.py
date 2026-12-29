"""Exercise the launcher change on private files, without root, SMACK or remounts."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
import installer as app
import launcher
import menu
import reconnect

STOCK = b'#!/bin/sh\n\nexport XDG_RUNTIME_DIR=/run/platform/weston\n/vw/hmi/runHMI.sh 2>&1\n'
PLUS = b'# BEGIN HMI+ USB BOOT\n/bin/sh /vw/hmiplus/boot.sh select || true\n# END HMI+ USB BOOT\n'
GUARD = (ROOT / 'src/mute_guard.py').read_bytes()
MENU = (ROOT / 'src/menu_priority.py').read_bytes()
BLOCK = reconnect.SCRIPT.block


def with_plus(hook):
    """HMI+ always inserts its block directly after the first line."""
    return hook.replace(launcher.SHEBANG, launcher.SHEBANG + PLUS, 1)


class Launcher(unittest.TestCase):
    def stub(self, obj, attr, value):
        p = patch.object(obj, attr, value)
        p.start()
        self.addCleanup(p.stop)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.usb = base / 'MOI3-FIXES'
        self.vw = base / 'vw'
        self.usb.mkdir()
        self.vw.mkdir()
        self.hook = self.vw / 'hmiroot.sh'
        self.home = self.vw / 'lg-moi3-fixes'
        self.service = base / 'audiomgnt'
        self.service.write_bytes(b'known service')
        (self.usb / 'mute_guard.py').write_bytes(GUARD)
        (self.usb / 'menu_priority.py').write_bytes(MENU)
        (self.usb / 'action.txt').write_text('install reconnect\n')
        self.put(STOCK)
        for attr, value in (('PART', (str(self.vw), 'dev')), ('HOOK', str(self.hook)), ('HOME', str(self.home)),
                            ('STOCK_HOOK', app.sha(STOCK))):
            self.stub(launcher, attr, value)
        self.stub(reconnect, 'BUILDS', ({str(self.service): app.sha(b'first build')}, {str(self.service): app.sha(b'known service')}))
        self.unfinished = base / 'unfinished'
        self.stub(reconnect.mute_guard, 'UNFINISHED', str(self.unfinished))
        self.mode, self.mounts, self.labels = 'ro', [], {str(self.hook): launcher.LABEL}
        self.active = {'system-update.target': 'active', 'vw-hmi.service': 'inactive'}
        self.stub(app, 'log', lambda *_: None)
        self.stub(app, 'mount_state', lambda *_: self.mode)
        self.stub(app, 'command', self.command)
        self.stub(os, 'chown', lambda *_: None)
        real = os.lstat

        def as_root(path, *args, **kwargs):
            fields = list(real(path, *args, **kwargs))
            fields[4:6] = [0, 0]
            return os.stat_result(fields)
        self.stub(launcher.os, 'lstat', as_root)

    def command(self, args, *unused):
        if args[0] == 'mount':
            self.mode = 'rw' if 'rw' in args[2].split(',') else 'ro'
            self.mounts.append(self.mode)
        elif args[0] == 'systemctl':
            return 'ActiveState=' + self.active[args[2]]
        elif args[:2] == ['chsmack', '-a']:
            self.labels[args[3]] = args[2]
        elif args[0] == 'chsmack':
            return '%s access="%s"' % (args[1], self.labels.get(args[1], launcher.LABEL))
        elif args[0] == 'sh':
            subprocess.run(args, check=True)
        elif args[0] == 'python2.7':
            compile(Path(args[-1]).read_text(), 'guard', 'exec')
        elif args != ['sync']:
            raise AssertionError(args)

    def put(self, data):
        self.hook.write_bytes(data)
        self.hook.chmod(0o755)

    def act(self, action, name='reconnect'):
        (self.usb / 'action.txt').write_text(action + ' ' + name + '\n')
        report, code = app.main(str(self.usb))
        line, = [l for l in report.splitlines() if l.startswith(name + ': ')]
        return line[len(name) + 2:], code

    def test_install_repeat_restore(self):
        for start in (STOCK, with_plus(STOCK)):
            self.put(start)
            self.assertEqual(self.act('read'), ('READ factory', 0))
            self.assertEqual(self.act('install'), ('INSTALLED', 0))
            self.assertEqual((self.home / 'mute_guard.py').read_bytes(), GUARD)
            self.assertEqual(self.hook.read_bytes().count(BLOCK), 1)
            self.assertEqual(self.hook.stat().st_mode & 0o777, 0o755)
            self.assertEqual(self.act('read'), ('READ fixed', 0))
            self.assertEqual(self.act('install'), ('UNCHANGED fixed', 0))
            self.assertEqual(self.act('restore'), ('RESTORED', 0))
            self.assertEqual(self.hook.read_bytes(), start)
            self.assertFalse(self.home.exists())
            self.assertEqual(self.act('restore'), ('UNCHANGED factory', 0))
            self.assertEqual((self.usb / ('hmiroot-' + app.sha(start) + '.before')).read_bytes(), start)
        self.assertEqual(self.mounts, ['rw', 'ro'] * 4)
        self.assertEqual(self.mode, 'ro')

    def test_hmi_plus_installed_or_removed_later(self):
        self.act('install')
        self.put(with_plus(self.hook.read_bytes()))
        self.assertEqual(self.act('install'), ('UNCHANGED fixed', 0))
        # HMI+ removes only its own block.
        both = self.hook.read_bytes()
        self.put(both.replace(PLUS, b'', 1))
        self.assertEqual(self.act('read'), ('READ fixed', 0))
        self.put(both)
        self.assertEqual(self.act('restore'), ('RESTORED', 0))
        self.assertEqual(self.hook.read_bytes(), with_plus(STOCK))

    def test_hmi_plus_accepts_our_blocks(self):
        # HMI+ stops if a launcher has another line like this.
        for name, script in app.SCRIPTS:
            self.assertIsNone(re.search(r'MOI3.*BOOT|HMI\+.*BOOT', script.block.decode()), name)

    def test_scripts_are_independent(self):
        files = {'reconnect': 'mute_guard.py', 'menu': 'menu_priority.py'}
        for start in (STOCK, with_plus(STOCK)):
            for first, second in (('reconnect', 'menu'), ('menu', 'reconnect')):
                for removed in (first, second):
                    kept, = {first, second} - {removed}
                    self.put(start)
                    self.assertEqual(self.act('install', first), ('INSTALLED', 0))
                    alone = self.hook.read_bytes()
                    self.assertEqual(self.act('read', second), ('READ factory', 0))
                    self.assertEqual(self.act('install', second), ('INSTALLED', 0))
                    self.assertEqual(self.act('read', first), ('READ fixed', 0))
                    self.assertEqual(self.act('install', first), ('UNCHANGED fixed', 0))
                    self.assertEqual(self.act('restore', removed), ('RESTORED', 0))
                    self.assertEqual(self.act('read', removed), ('READ factory', 0))
                    self.assertEqual(self.act('read', kept), ('READ fixed', 0))
                    self.assertEqual([p.name for p in self.home.iterdir()], [files[kept]])
                    if removed == second:
                        self.assertEqual(self.hook.read_bytes(), alone)
                    self.assertEqual(self.act('restore', kept), ('RESTORED', 0))
                    self.assertEqual(self.hook.read_bytes(), start)
                    self.assertFalse(self.home.exists())

    def test_menu_does_not_need_a_known_audio_service(self):
        self.service.write_bytes(b'another service')
        self.assertEqual(self.act('install', 'menu'), ('INSTALLED', 0))
        self.assertEqual((self.home / 'menu_priority.py').read_bytes(), MENU)

    def test_upgrade_from_1_3_0(self):
        # That release wrote exactly this block and had only the reconnection script.
        self.home.mkdir()
        (self.home / 'mute_guard.py').write_bytes(GUARD)
        self.put(launcher.SHEBANG + b'''# BEGIN LG MOI3 FIXES RECONNECT
( [ ! -f /vw/lg-moi3-fixes/mute_guard.py ] || /usr/bin/systemd-run --no-block \\
 --unit=lg-moi3-mute-guard.service --property=Nice=3 --property=RuntimeMaxSec=90s \\
 /usr/bin/python2.7 -E -s -B /vw/lg-moi3-fixes/mute_guard.py ) >/dev/null 2>&1 &
# END LG MOI3 FIXES RECONNECT
''' + STOCK[len(launcher.SHEBANG):])
        self.assertEqual(self.act('install'), ('UNCHANGED fixed', 0))
        self.assertEqual(self.act('install', 'menu'), ('INSTALLED', 0))
        self.assertEqual(self.act('read'), ('READ fixed', 0))

    def test_unsupported(self):
        self.put(STOCK + b'# changed\n')
        self.assertEqual(self.act('install'), ('SKIPPED unsupported firmware or launcher', 0))
        self.put(STOCK)
        self.service.write_bytes(b'another service')
        self.assertEqual(self.act('install'), ('SKIPPED unsupported firmware or launcher', 0))
        self.assertEqual(self.act('read'), ('READ factory unsupported firmware or launcher', 0))
        self.hook.unlink()
        self.assertEqual(self.act('install'), ('SKIPPED missing', 0))
        self.assertFalse(self.mounts)

    def test_restore_works_after_firmware_update(self):
        self.act('install')
        self.service.write_bytes(b'another service')
        self.put(self.hook.read_bytes() + b'# new release\n')
        self.assertEqual(self.act('restore'), ('RESTORED', 0))
        self.assertEqual(self.hook.read_bytes(), STOCK + b'# new release\n')
        self.assertFalse(self.home.exists())

    def test_repair_and_upgrade(self):
        self.act('install')
        (self.home / 'mute_guard.py').write_bytes(b'older')
        self.assertEqual(self.act('read'), ('READ partial', 0))
        self.assertEqual(self.act('install'), ('INSTALLED', 0))
        self.assertEqual((self.home / 'mute_guard.py').read_bytes(), GUARD)
        # A factory update replaced the launcher and left our folder behind.
        self.put(STOCK)
        self.assertEqual(self.act('read'), ('READ partial', 0))
        self.assertEqual(self.act('restore'), ('RESTORED', 0))
        self.assertFalse(self.home.exists())

    def test_switched_off_guard_is_reported_and_reset(self):
        self.act('install')
        self.unfinished.write_bytes(b'..')
        self.assertEqual(self.act('read'), ('READ fixed switched itself off', 0))
        self.assertTrue(self.unfinished.exists())
        self.assertEqual(self.act('install'), ('UNCHANGED fixed', 0))
        self.assertFalse(self.unfinished.exists())
        self.unfinished.write_bytes(b'.')
        self.assertEqual(self.act('restore'), ('RESTORED', 0))
        self.assertFalse(self.unfinished.exists())

    def test_refusals(self):
        damaged = STOCK.replace(launcher.SHEBANG, launcher.SHEBANG + reconnect.SCRIPT.begin)
        for change in ('damaged', 'normal mode', 'hmi running', 'rw', 'label', 'foreign file'):
            self.put(STOCK)
            self.mode = 'ro'
            self.active = {'system-update.target': 'active', 'vw-hmi.service': 'inactive'}
            self.labels[str(self.hook)] = launcher.LABEL
            if change == 'damaged':
                self.put(damaged)
            elif change == 'normal mode':
                self.active['system-update.target'] = 'inactive'
            elif change == 'hmi running':
                self.active['vw-hmi.service'] = 'active'
            elif change == 'rw':
                self.mode = 'rw'
            elif change == 'label':
                self.labels[str(self.hook)] = 'other'
            else:
                self.home.mkdir()
                (self.home / 'something').write_bytes(b'')
            before = self.hook.read_bytes()
            result, code = self.act('install')
            self.assertTrue(result.startswith('FAILED'), (change, result))
            self.assertEqual(code, 1)
            self.assertEqual(self.hook.read_bytes(), before)
            self.assertFalse(self.mounts, change)

    def test_interrupted_write(self):
        rename = os.rename
        for action in ('install', 'restore'):
            for nth in (1, 2):
                self.put(STOCK)
                if self.home.exists():
                    self.act('restore')
                if action == 'restore':
                    if nth == 2:
                        continue
                    self.act('install')
                before = self.hook.read_bytes()
                count = []

                def fail(a, b):
                    count.append(b)
                    if len(count) == nth:
                        raise OSError('synthetic failure')
                    rename(a, b)
                with patch.object(launcher.os, 'rename', fail):
                    result, code = self.act(action)
                self.assertIn('launcher is unchanged', result)
                self.assertEqual(code, 1)
                self.assertEqual(self.hook.read_bytes(), before)
                self.assertEqual(self.mode, 'ro')
                self.assertFalse(list(self.vw.glob('.new-*')))
                self.assertTrue(self.act(action)[0] in ('INSTALLED', 'RESTORED'))

    def test_unsafe_mount(self):
        def stuck(mode, part=None):
            if mode == 'ro':
                raise app.Stop('stuck')
        self.stub(app, 'remount', stuck)
        result, code = self.act('install')
        self.assertTrue(result.startswith('DANGER'))
        self.assertEqual(code, 1)

    def test_launcher_without_guard_file(self):
        script = self.vw / 'run.sh'
        block = BLOCK.replace(b'/vw/lg-moi3-fixes', str(self.home).encode())
        script.write_bytes(b'#!/bin/sh\nset -e\n' + block + b'wait\necho started\n')
        done = subprocess.run(['sh', str(script)], capture_output=True, check=True)
        self.assertEqual((done.stdout, done.stderr), (b'started\n', b''))


if __name__ == '__main__':
    unittest.main()
