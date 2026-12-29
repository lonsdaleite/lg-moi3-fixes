"""LG MOI3 updater. Python 2.7 on the head unit, Python 3 for offline tests."""
from __future__ import print_function

import errno
import hashlib
import os
import pwd
import signal
import stat
import subprocess
import sys
import time

import carplay
import launcher
import menu
import reconnect
import simplenav

MOUNT = '/lge/app_rw'
DEVICE = '/dev/mmcblk0p19'
COUNTER = '/data/simplenav-fix.count'
USER = 'sint_sec_simplenav'
SOCKET = '/tmp/Simple_Socket'
# Each executable has its own set of verified factory/fixed pairs.
PATCHES = (('simplenav', simplenav), ('carplay', carplay))
SCRIPTS = (('reconnect', reconnect.SCRIPT), ('menu', menu.SCRIPT))
TARGETS = tuple(name for name, _ in PATCHES + SCRIPTS)


class Stop(Exception):
    pass


class Unsafe(Stop):
    """Stop the whole run if the last write or its partition is unsafe."""


def require(ok, message):
    if not ok:
        raise Stop(message)


def log(message):
    try:
        print(message)
        sys.stdout.flush()
    except (IOError, OSError, ValueError):
        pass


def read(path):
    with open(path, 'rb') as f:
        return f.read()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(131072), b''):
            h.update(block)
    return h.hexdigest()


def save(path, data, exclusive=False):
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | (os.O_EXCL if exclusive else os.O_TRUNC)
    with os.fdopen(os.open(path, flags, 0o600), 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def command(args, timeout=12):
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    end = time.time() + timeout
    while proc.poll() is None:
        if time.time() >= end:
            proc.kill()
            raise Stop('Timeout: ' + args[0])
        time.sleep(0.05)
    out = proc.stdout.read().decode('utf-8', 'replace').strip()
    log('%s -> %d %s' % (' '.join(args), proc.returncode, out))
    require(proc.returncode == 0, 'Failed: ' + ' '.join(args))
    return out


def mount_state(target=None, part=None):
    mount, device = part or (MOUNT, DEVICE)
    rows = [line.split() for line in read('/proc/mounts').decode('utf-8', 'replace').splitlines()]
    found = [r for r in rows if r[1] == mount]
    require(len(found) == 1 and found[0][0] == device and found[0][2] == 'ext4',
            'Unexpected partition at ' + mount)
    if target:
        require(not any(r[1].startswith(mount + '/') and
                        (r[1] == target or target.startswith(r[1] + '/')) for r in rows),
                'Mount over target or parent directory')
    mode = found[0][3].split(',')[0]
    require(mode in ('ro', 'rw'), 'Unknown mount mode')
    return mode


def remount(mode, part=None):
    mount, device = part or (MOUNT, DEVICE)
    options = {'rw': 'rw,noatime,lazytime,data=ordered,barrier=1,remount',
               'ro': 'ro,noatime,lazytime,noload,barrier=1,remount'}
    for opts in (options[mode], 'remount,' + mode):
        if mount_state(None, part) == mode:
            return
        try:
            command(['mount', '-o', opts, device, mount], 20)
        except (Stop, OSError) as exc:
            log(str(exc))
    require(mount_state(None, part) == mode, 'Cannot confirm partition mode ' + mode)


def identity(s):
    require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and
            (s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode)) == (0, 0, 0o755),
            'Unexpected type, links, owner or mode')
    return s.st_dev, s.st_ino, s.st_size


def metadata(name, path):
    require(os.path.realpath(path) == path, 'Unexpected symlink')
    key = identity(os.lstat(path))
    require(key[0] == os.stat(MOUNT).st_dev, 'Wrong device')
    label = command(['chsmack', path])
    for field in ('access', 'execute'):
        require('%s="%s::app"' % (field, name) in label, 'Unexpected SMACK labels')
    return key, label


def check_idle(name, path):
    require(command(['systemctl', 'is-active', 'system-update.target']) == 'active',
            'System update mode required')
    require(command(['systemctl', 'show', name + '.service', '-p', 'ActiveState']) ==
            'ActiveState=inactive', 'Service is not inactive')
    for pid in os.listdir('/proc'):
        if pid.isdigit():
            try:
                busy = os.path.samefile('/proc/%s/exe' % pid, path)
            except (IOError, OSError) as exc:
                if exc.errno not in (errno.ENOENT, errno.ESRCH):
                    raise
                continue
            require(not busy, 'Executable is in use')


def trial(data):
    """Only simplenav has a socket-based startup check. Do not run a second CarPlay."""
    require(not os.path.lexists(SOCKET), 'Simple_Socket already exists')
    user = pwd.getpwnam(USER)

    def child():
        os.setsid()
        os.initgroups(USER, user.pw_gid)
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)

    path = '/tmp/moi3-trial-%d' % os.getpid()
    fd = os.open(path, os.O_WRONLY | os.O_EXCL | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    proc = None
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.chmod(path, 0o755)
        with open(os.devnull, 'r+b') as null:
            proc = subprocess.Popen([path], cwd='/tmp', stdin=null, stdout=null,
                                    stderr=subprocess.STDOUT, close_fds=True, preexec_fn=child)
        end = time.time() + 12
        while time.time() < end and proc.poll() is None:
            if os.path.exists(SOCKET) and stat.S_ISSOCK(os.lstat(SOCKET).st_mode):
                time.sleep(2)
                if proc.poll() is None:
                    return
                break
            time.sleep(.2)
        raise Stop('simplenav trial failed')
    finally:
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
            proc.wait()
        os.unlink(path)
        if proc is not None and os.path.lexists(SOCKET) and stat.S_ISSOCK(os.lstat(SOCKET).st_mode):
            os.unlink(SOCKET)


def prepare_counter():
    user = pwd.getpwnam(USER)
    if not os.path.lexists(COUNTER):
        os.close(os.open(COUNTER, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644))
    s = os.lstat(COUNTER)
    require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1, 'Unsafe counter path')
    os.chown(COUNTER, user.pw_uid, user.pw_gid)
    os.chmod(COUNTER, 0o644)
    command(['chsmack', '-a', 'simplenav::app', COUNTER])
    pid = os.fork()
    if pid == 0:
        try:
            fd = os.open('/proc/self/attr/current', os.O_WRONLY)
            os.write(fd, b'simplenav::app')
            os.close(fd)
            os.initgroups(USER, user.pw_gid)
            os.setgid(user.pw_gid)
            os.setuid(user.pw_uid)
            os.close(os.open(COUNTER, os.O_WRONLY | os.O_APPEND | os.O_NONBLOCK | os.O_NOFOLLOW))
        except BaseException:
            os._exit(1)
        os._exit(0)
    require(os.waitpid(pid, 0)[1] == 0, 'Counter is not writable by simplenav')


def select_variant(patch, current):
    matches = [v for v in patch.VARIANTS if current in v[:2]]
    if not matches:
        return None
    stock, fixed, _ = matches[0]
    require(len(matches) == 1 and stock != fixed, 'Ambiguous file hash')
    return matches[0]


def transform(data, variant, installing):
    stock, fixed, changes = variant
    source, wanted = (stock, fixed) if installing else (fixed, stock)
    require(sha(data) == source, 'Source hash mismatch')
    if not installing:
        changes = [(off, new, old) for off, old, new in reversed(changes)]
    for off, old, new in changes:
        require(off >= 0 and len(old) == len(new) and data[off:off+len(old)] == old,
                'Patch definition disagrees with source')
        data = data[:off] + new + data[off+len(old):]
    require(sha(data) == wanted, 'Output hash mismatch')
    return data, changes


def write_parts(stream, changes):
    for off, old, new in changes:
        stream.seek(off)
        stream.write(new)
        stream.flush()
        os.fsync(stream.fileno())


def change(name, path, before, source, wanted, changes):
    def verify(expected):
        require(digest(path) == expected, 'Readback mismatch')
        require(metadata(name, path) == before, 'File metadata changed')

    try:
        remount('rw')
        require(mount_state(path) == 'rw', 'Cannot write program partition')
        check_idle(name, path)
        require(metadata(name, path) == before, 'Target changed before write')
        with os.fdopen(os.open(path, os.O_RDWR | os.O_NOFOLLOW), 'r+b', 0) as f:
            require(identity(os.fstat(f.fileno())) == before[0] and sha(f.read()) == source,
                    'Source changed before write')
            try:
                write_parts(f, changes)
                verify(wanted)
            except Exception as exc:
                log('Write failed: %s' % exc)
                # Only undo our own in-flight write on the already verified descriptor.
                try:
                    write_parts(f, [(off, new, old) for off, old, new in reversed(changes)])
                    verify(source)
                except Exception as rollback:
                    raise Unsafe('Rollback unverified: %s' % rollback)
                raise Stop('Write failed, original bytes restored and verified')
    finally:
        try:
            remount('ro')
        except Exception as exc:
            raise Unsafe('Cannot confirm read-only mount: %s' % exc)
    try:
        verify(wanted)
    except Exception as exc:
        raise Unsafe('Final verification failed: %s' % exc)


def process(folder, name, patch, action):
    path = MOUNT + '/smartlink/' + name + '/' + name
    if not os.path.lexists(path):
        return 'SKIPPED missing'
    require(os.path.realpath(path) == path and stat.S_ISREG(os.lstat(path).st_mode),
            'Expected a regular file, no symlinks')
    current = digest(path)
    log('%s SHA-256 %s' % (name, current))
    variant = select_variant(patch, current)
    if variant is None:
        return 'SKIPPED unknown SHA-256 ' + current
    stock, fixed, _ = variant
    state = 'factory' if current == stock else 'fixed'
    if action == 'read':
        info = 'READ ' + state + ' ' + current
        if name == 'simplenav' and os.path.lexists(COUNTER):
            counter = os.lstat(COUNTER)
            if stat.S_ISREG(counter.st_mode) and counter.st_size % 8 == 0:
                info += ' counter_records=%d' % (counter.st_size // 8)
        return info
    installing = action == 'install'
    wanted = fixed if installing else stock
    if current == wanted:
        return 'UNCHANGED ' + state + ' ' + current
    require(mount_state(path) == 'ro', 'Expected read-only mount')
    check_idle(name, path)
    before = metadata(name, path)
    original = read(path)
    output, changes = transform(original, variant, installing)
    if installing:
        backup = os.path.join(folder, name + '-' + stock + '.factory')
        if not os.path.lexists(backup):
            save(backup, original, exclusive=True)
            command(['sync'], 30)
        require(stat.S_ISREG(os.lstat(backup).st_mode) and digest(backup) == stock,
                'Invalid factory backup')
        if name == 'simplenav':
            trial(original)
            trial(output)
    change(name, path, before, current, wanted, changes)
    if installing and name == 'simplenav':
        try:
            prepare_counter()
        except Exception as exc:
            return 'INSTALLED %s WARNING counter: %s' % (wanted, exc)
    return ('INSTALLED ' if installing else 'RESTORED ') + wanted


def main(folder):
    args = read(os.path.join(folder, 'action.txt')).decode('ascii').split()
    require(len(args) in (1, 2) and args[0] in ('read', 'install', 'restore'),
            'Expected read, install or restore and an optional target')
    target = args[1] if len(args) == 2 else 'all'
    require(target in ('all',) + TARGETS, 'Unknown target')
    results = ['action=' + ' '.join(args)]
    failed, unsafe = False, False
    jobs = [(name, lambda n=name, p=patch: process(folder, n, p, args[0])) for name, patch in PATCHES]
    jobs += [(name, lambda s=script: launcher.process(s, sys.modules[__name__], folder, args[0])) for name, script in SCRIPTS]
    for name, job in jobs:
        if unsafe:
            result = 'NOT RUN unsafe state'
        elif target not in ('all', name):
            result = 'NOT SELECTED'
        else:
            try:
                result = job()
            except Unsafe as error:
                result = 'DANGER do not resume: %s' % error
                unsafe = failed = True
            except Exception as error:
                result = 'FAILED: %s' % error
                failed = True
        results.append('%s: %s' % (name, result))
        log(results[-1])
    return '\n'.join(results), int(failed)


if __name__ == '__main__':
    folder = sys.argv[1]
    try:
        report, code = main(folder)
    except Exception as error:
        report, code = 'FAILED: %s' % error, 1
        log(report)
    save(os.path.join(folder, 'result.txt'), (report + '\n').encode('utf-8'))
    sys.exit(code)
