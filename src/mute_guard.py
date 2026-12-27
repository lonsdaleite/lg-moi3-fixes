"""Release a stale MU1988/MU1989 eCall mute after a restart. Python 2.7, needs root on the unit.

Acts only if FCT_AMP_ECALL_MUTE is started while its own target is stopped and neither the
physical input nor the emergency unit asks for it. Any doubt or error leaves the unit as is.
"""
from __future__ import print_function
import hashlib
import json
import os
import socket
import struct
import sys
import time
import uuid

EXE = '/lge/app_ro/audiomgnt/audiomgnt'
LIB = '/lge/app_ro/lib64/libAudioManagement.so'
# The two releases differ only in build IDs and the build date, the code is identical.
BUILDS = (
    # MU1989
    {EXE: '2e536816f257ac3e95c1b88d43c881bad3c3b461148b4716cbaf992e35541a60',
     LIB: 'f2bd2b9447343a0db17e34e78a8c86b97c662f5e32832c03b4199da0345e7460'},
    # MU1988
    {EXE: '13d6704be7ebfef74681afc03315f3b955cdd53b7a4369031a6af77a8d07c29c',
     LIB: '42c48344cc922ddc65597d181e8f6e3ab5cf0a35feddb4ec68bb7ec7e7bfdd99'},
)
CHANNEL = 'FCT_AMP_ECALL_MUTE'
URI = '/audiomanagement/connections/646fda12-f747-5a7c-afc1-d917b971006e'
PORT = 49253
STARTED, STOPPED = 0, 2
ATTEMPTS = 3
# One byte per start that sent a request and did not get through the next few seconds.
UNFINISHED = '/data/lg-moi3-mute-guard.unfinished'
LIMIT = 2
STABLE = .3     # an ordinary release passes through the same state for a few ms


class Refuse(Exception):
    pass


def now():
    """Seconds since boot. The unit corrects its date by months or years while the guard runs."""
    return os.times()[4]


class Audio(object):
    """Read-only view of the running factory service."""
    def __init__(self):
        found = {}
        for path in (EXE, LIB):
            h = hashlib.sha256()
            with open(path, 'rb') as f:
                for block in iter(lambda: f.read(262144), b''):
                    h.update(block)
            found[path] = h.hexdigest()
        if found not in BUILDS:
            raise Refuse('unknown audio service')
        self.mem = self.elem = None

    def attach(self):
        for pid in os.listdir('/proc'):
            try:
                if not pid.isdigit() or os.readlink('/proc/' + pid + '/exe') != EXE:
                    continue
                rows = [l.split() for l in open('/proc/' + pid + '/maps')]
            except (IOError, OSError):
                continue
            base = dict((r[5], int(r[0].split('-')[0], 16)) for r in rows
                        if len(r) == 6 and r[2] == '00000000' and r[5] in (EXE, LIB))
            if len(base) == 2:
                self.base = base
                self.mem = open('/proc/' + pid + '/mem', 'rb', 0)
                return True
        return False

    def get(self, at, fmt):
        self.mem.seek(at)
        return struct.unpack('<' + fmt, self.mem.read(struct.calcsize('<' + fmt)))

    def label(self, at):
        ptr, size = self.get(at, 'QQ')
        if not ptr or not 0 < size <= 80:
            return ''
        self.mem.seek(ptr)
        return self.mem.read(size)

    def find(self):
        handle, = self.get(self.base[EXE] + 0x21028, 'Q')
        self.obj = handle and self.get(handle + 0x68, 'Q')[0]
        table = self.obj and self.get(self.obj + 0x7a0, 'Q')[0]
        if not table:
            return False
        todo, seen = [self.get(table + 0x258, 'Q')[0]], set()
        while todo and len(seen) < 200:
            node = todo.pop()
            if not node or node in seen:
                continue
            seen.add(node)
            todo.extend(self.get(node + 0x10, 'QQ'))
            elem, = self.get(node + 0x40, 'Q')
            if elem and self.label(elem + 8) == CHANNEL:
                self.elem = elem
                return True
        return False

    def state(self):
        if not self.elem and not self.find():
            return None
        kls, bap, pin, target = self.get(self.obj + 0x1549, 'BBBi')
        cache, = self.get(self.base[LIB] + 0x2904a4, 'i')
        queued, status = self.get(self.elem + 0xb8, 'Ii')
        first, last = self.get(self.obj + 0x1218, 'QQ')
        return dict(kls=kls, bap=bap, pin=pin, target=target, cache=cache, queued=queued,
                    status=status, requests=last - first)


def stale(s):
    # `queued` is only logged: the service can leave it at 1 with an empty request list.
    return bool(s) and dict(s, queued=0) == dict(
        kls=1, bap=0, pin=0, cache=0, target=STOPPED, status=STARTED, queued=0, requests=0)


def post(status, ident, check=None):
    """Connect first, so that `check` runs immediately before the request leaves."""
    body = json.dumps(dict(status=status, postIdentifier=ident))
    data = ('POST %s HTTP/1.0\r\nHost: [::1]:%d\r\nContent-Type: application/json\r\n'
            'Content-Length: %d\r\nConnection: close\r\n\r\n%s' % (URI, PORT, len(body), body))
    s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    s.settimeout(2)
    try:
        s.connect(('::1', PORT))
        if check and not check():
            return None
        s.sendall(data.encode('ascii'))
        return s.recv(4096).split(b'\r\n')[0].decode('ascii', 'replace')
    finally:
        s.close()


def unfinished():
    try:
        return os.lstat(UNFINISHED).st_size
    except OSError:
        return 0


def mark():
    fd = os.open(UNFINISHED, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, b'.')
        os.fsync(fd)
    finally:
        os.close(fd)
    fd = os.open(os.path.dirname(UNFINISHED), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def guard(seconds, log, injected=None, before=None):
    """`injected` is a bench-only hook between the last check and the request.

    `before` runs once, ahead of the first request.
    """
    end = now() + seconds
    audio = Audio()
    while not audio.attach():
        if now() > end:
            return 'no service'
        time.sleep(.05)
    seen = [None]

    def look():
        s = audio.state()
        if s != seen[0]:
            log('state', json.dumps(s, sort_keys=True))
            seen[0] = s
        return s

    def wait_stale(limit):
        since = None
        while now() < limit:
            if not stale(look()):
                since = None
            elif since is None:
                since = now()
            elif now() - since >= STABLE:
                return True
            time.sleep(.02)
        return False

    def check():
        ok = stale(audio.state())
        if ok and injected:
            injected()
        return ok

    def settle():
        # Once the release is confirmed the service handles any later input itself. Until then
        # a genuine input may have been overtaken by the request, only that case is put back.
        until = now() + 1
        lost = None
        settled = 0
        while now() < until:
            s = look()
            settled = settled + 1 if s['target'] == s['status'] == STOPPED else 0
            if settled == 2:
                return 'released'
            if s['target'] == STARTED and s['status'] == STOPPED and not s['requests']:
                lost = lost or now()
                if now() - lost >= .02:
                    log('restore', post('started', 'AMTGEN' + str(uuid.uuid4())[6:]))
                    time.sleep(.05)
                    look()
                    return 'restored'
            else:
                lost = None
            time.sleep(.003)
        return 'kept' if s['target'] == s['status'] == STARTED else 'no effect'

    result, sent = 'not needed', 0
    while wait_stale(end):
        if sent == ATTEMPTS:
            return 'gave up'
        if before and not sent:
            before()
            before = None
        # The service keeps the emergency unit's own request flag for its internal IDs, so a
        # genuine request that slips in stays visible and can be put back.
        reply = post('stopped', 'AMTGEN' + str(uuid.uuid4())[6:], check)
        if reply is None:
            result = 'changed'
            continue
        sent += 1
        log('sent', reply)
        result = settle()
        # A short input right at the request can bring the stale state back.
        end = now() + 2
    return result


def check_only():
    """Print what the guard would see. Sends one GET, never a change."""
    audio = Audio()
    print('attached', audio.attach())
    print('state', json.dumps(audio.state(), sort_keys=True))
    s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    s.settimeout(2)
    try:
        s.connect(('::1', PORT))
        s.sendall(('GET %s HTTP/1.0\r\nHost: [::1]:%d\r\nConnection: close\r\n\r\n' % (URI, PORT)).encode('ascii'))
        reply = b''
        while len(reply) < 65536:
            part = s.recv(4096)
            if not part:
                break
            reply += part
    finally:
        s.close()
    head, _, body = reply.partition(b'\r\n\r\n')
    data = json.loads(body.decode('utf-8')).get('data', {})
    print('api', head.split(b'\r\n')[0].decode('ascii', 'replace'), data.get('name'), data.get('status'))


def main():
    if sys.argv[1:] == ['--check']:
        return check_only()
    if sys.argv[1:]:
        raise SystemExit('Unknown argument')
    # One attempt per boot, /run is empty after a restart.
    fd = os.open('/run/mute-guard.log', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    out = os.fdopen(fd, 'w', 1)

    def log(*args):
        print(open('/proc/uptime').read().split()[0], *args, file=out)
    log('begin')
    # A crash of the audio service restarts the whole unit. Do not repeat that on every start.
    if unfinished() >= LIMIT:
        return log('result', 'switched off, the unit restarted right after earlier requests')
    marked = []

    def before():
        mark()
        marked.append(True)
    try:
        log('result', guard(60, log, before=before))
    except Exception as err:
        log('result', type(err).__name__, err)
    if marked:
        time.sleep(5)
        os.unlink(UNFINISHED)
        log('finished')


if __name__ == '__main__':
    main()
