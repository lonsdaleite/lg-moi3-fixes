"""Start small scripts from the factory HMI launcher. Shared by the reconnection and menu fixes.

Factory binaries are not changed. Each script is a separate file on the HMI partition. The launcher
gets one marked block per fix next to an optional HMI+ block. None of them depends on another.
"""
import os
import re
import stat

PART = ('/vw', '/dev/mmcblk0p55')
HOOK = '/vw/hmiroot.sh'
HOME = '/vw/lg-moi3-fixes'
LABEL = 'common::lib'
STOCK_HOOK = 'e6922d8fbe2733156714605432c6b12d67008fca3fe3fbaa7820ac261daa6439'
SHEBANG = b'#!/bin/sh\n'
PLUS = re.compile(b'^# BEGIN HMI\\+ USB BOOT\n.*?^# END HMI\\+ USB BOOT\n', re.S | re.M)
ANY = re.compile(b'^# BEGIN LG MOI3 FIXES ([A-Z]+)\n.*?^# END LG MOI3 FIXES \\1\n', re.S | re.M)
FILES = ('mute_guard.py', 'menu_priority.py')


class Script(object):
    """One script and its block. `supported`, `tripped` and `clear` are optional functions."""
    def __init__(self, mark, name, unit, properties, supported=None, tripped=None, clear=None):
        self.name = name
        self.supported = supported or (lambda app: True)
        self.tripped = tripped or (lambda: False)
        self.clear = clear or (lambda: None)
        # HMI+ refuses launchers with other lines that match "MOI3.*BOOT".
        self.begin = b'# BEGIN LG MOI3 FIXES ' + mark + b'\n'
        self.end = b'# END LG MOI3 FIXES ' + mark + b'\n'
        self.block = self.begin + ('''( [ ! -f /vw/lg-moi3-fixes/%s ] || /usr/bin/systemd-run --no-block \\
 --unit=%s.service %s \\
 /usr/bin/python2.7 -E -s -B /vw/lg-moi3-fixes/%s ) >/dev/null 2>&1 &
''' % (name, unit, ' '.join('--property=' + p for p in properties), name)).encode('ascii') + self.end


def factory(hook):
    """The launcher without any of our blocks. A damaged or repeated marker is an error."""
    marks = [m.group(1) for m in ANY.finditer(hook)]
    rest = ANY.sub(b'', hook)
    if len(set(marks)) != len(marks) or b'LG MOI3 FIXES' in rest or not rest.startswith(SHEBANG):
        raise ValueError('Unexpected launcher contents')
    return rest


def wanted_hook(script, hook, installing):
    factory(hook)
    if installing and script.block in hook:
        return hook  # HMI+ may have been installed later and put its block first.
    rest = re.sub(b'^' + script.begin + b'.*?^' + script.end, b'', hook, 1, re.S | re.M)
    return SHEBANG + script.block + rest[len(SHEBANG):] if installing else rest


def process(script, app, folder, action):
    require = app.require
    guard = app.read(os.path.join(folder, script.name))
    target = HOME + '/' + script.name
    if not os.path.lexists(HOOK):
        return 'SKIPPED missing'
    require(os.path.realpath(HOOK) == HOOK and stat.S_ISREG(os.lstat(HOOK).st_mode),
            'Expected a regular launcher, no symlinks')
    for path in (HOME, target):
        require(not os.path.islink(path), 'Unexpected symlink ' + path)
    hook = app.read(HOOK)
    app.log('hmiroot.sh SHA-256 %s' % app.sha(hook))
    rest = factory(hook)
    present = os.path.lexists(HOME)
    if hook == wanted_hook(script, hook, False) and not os.path.lexists(target):
        state = 'factory'
    elif hook == wanted_hook(script, hook, True) and os.path.isfile(target) and app.read(target) == guard:
        state = 'fixed'
    else:
        state = 'partial'
    supported = (script.supported(app) and app.sha(PLUS.sub(b'', rest, 1)) == STOCK_HOOK)
    if action == 'read':
        return 'READ %s%s%s' % (state, '' if supported else ' unsupported firmware or launcher',
                                ' switched itself off' if script.tripped() else '')
    installing = action == 'install'
    if state == ('fixed' if installing else 'factory'):
        script.clear()
        return 'UNCHANGED ' + state
    if installing and not supported:
        return 'SKIPPED unsupported firmware or launcher'
    if present:
        require(stat.S_ISDIR(os.lstat(HOME).st_mode) and
                all(n in FILES or n.startswith('.new-') for n in os.listdir(HOME)),
                'Unexpected files in ' + HOME)

    def idle():
        for unit, want in (('system-update.target', 'active'), ('vw-hmi.service', 'inactive')):
            require(app.command(['systemctl', 'show', unit, '-p', 'ActiveState']) == 'ActiveState=' + want,
                    'System update mode required')

    require(app.mount_state(HOOK, PART) == 'ro', 'Expected read-only mount')
    idle()
    before = os.lstat(HOOK)
    require(before.st_nlink == 1 and (before.st_uid, before.st_gid) == (0, 0) and
            stat.S_IMODE(before.st_mode) & 0o500 == 0o500, 'Unexpected launcher owner or mode')
    label = app.command(['chsmack', HOOK])
    require('access="%s"' % LABEL in label and 'execute=' not in label, 'Unexpected SMACK labels')
    if installing:
        backup = os.path.join(folder, 'hmiroot-' + app.sha(hook) + '.before')
        if not os.path.lexists(backup):
            app.save(backup, hook, exclusive=True)
            app.command(['sync'], 30)
        require(app.read(backup) == hook, 'Invalid launcher backup')

    def replace(path, data, mode):
        """Atomic, a power loss leaves either the old file or the new one."""
        temp = os.path.join(os.path.dirname(path), '.new-' + os.path.basename(path))
        if os.path.lexists(temp):
            os.unlink(temp)
        try:
            app.save(temp, data, exclusive=True)
            os.chown(temp, 0, 0)
            os.chmod(temp, mode)
            app.command(['chsmack', '-a', LABEL, temp])
            require(app.command(['chsmack', temp]).replace(temp, path) ==
                    label.replace(HOOK, path), 'Cannot set SMACK label')
            app.command(['sh', '-n', temp] if path == HOOK else ['python2.7', '-B', '-c',
                        'import sys; compile(open(sys.argv[1]).read(), "guard", "exec")', temp])
            require(app.read(temp) == data, 'Readback mismatch')
            os.rename(temp, path)
        finally:
            if os.path.lexists(temp):
                os.unlink(temp)
        sync(os.path.dirname(path))
        require(app.read(path) == data, 'Readback mismatch')

    def sync(path):
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    mode = stat.S_IMODE(before.st_mode)
    wanted = wanted_hook(script, hook, installing)
    try:
        app.remount('rw', PART)
        idle()
        require(app.read(HOOK) == hook, 'Launcher changed before write')
        try:
            if installing:
                # The launcher starts the guard only if it is there, so the order is safe.
                if not present:
                    os.mkdir(HOME, 0o755)
                    app.command(['chsmack', '-a', LABEL, HOME])
                replace(target, guard, 0o644)
            if wanted != hook:
                replace(HOOK, wanted, mode)
            if not installing and present:
                for name in os.listdir(HOME):
                    if name == script.name or name.startswith('.new-'):
                        os.unlink(os.path.join(HOME, name))
                if not os.listdir(HOME):
                    os.rmdir(HOME)
                sync(PART[0])
        except Exception as exc:
            app.log('Write failed: %s' % exc)
            try:
                if app.read(HOOK) != hook:
                    replace(HOOK, hook, mode)
            except Exception as rollback:
                raise app.Unsafe('Launcher rollback unverified: %s' % rollback)
            raise app.Stop('Write failed, launcher is unchanged: %s' % exc)
    finally:
        try:
            app.remount('ro', PART)
        except Exception as exc:
            raise app.Unsafe('Cannot confirm read-only mount: %s' % exc)
    if app.read(HOOK) != wanted or os.path.lexists(target) != installing:
        raise app.Unsafe('Final verification failed')
    script.clear()
    return 'INSTALLED' if installing else 'RESTORED'
