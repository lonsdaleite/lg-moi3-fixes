"""Decisions of the mute guard against a scripted audio service."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import mute_guard as guard

IDLE = dict(kls=1, bap=0, pin=0, target=guard.STOPPED, cache=0, queued=0, status=guard.STOPPED, requests=0)
STALE = dict(IDLE, status=guard.STARTED)


class Service:
    """`relapses` releases are undone by a delayed command 4 ms later."""
    def __init__(self, relapses=0, state=STALE, ignore=False):
        self.now, self.relapses, self.current, self.ignore = 0.0, relapses, dict(state), ignore
        self.sent, self.later = [], []

    def sleep(self, seconds):
        self.now += seconds
        while self.later and self.later[0][0] <= self.now:
            self.current = self.later.pop(0)[1]

    def post(self, status, ident, check=None):
        if check and not check():
            return None
        self.sent.append(status)
        if status == 'started':
            self.current = dict(self.current, status=guard.STARTED)
        elif not self.ignore:
            self.current = dict(self.current, status=guard.STOPPED)
            if self.relapses:
                self.relapses -= 1
                self.later.append((self.now + .004, dict(STALE)))
        return 'HTTP/1.0 200 OK'

    attach = lambda self: True
    state = lambda self: dict(self.current)


class Guard(unittest.TestCase):
    def run_guard(self, service, injected=None):
        with patch.object(guard, 'Audio', lambda: service), patch.object(guard, 'post', service.post), \
                patch.object(guard, 'now', lambda: service.now), patch.object(guard.time, 'sleep', service.sleep):
            return guard.guard(60, lambda *_: None, injected)

    def test_single_release(self):
        service = Service()
        self.assertEqual(self.run_guard(service), 'released')
        self.assertEqual(service.sent, ['stopped'])
        self.assertLess(service.now, 4)

    def test_relapse_is_released_again(self):
        for relapses in (1, 2):
            service = Service(relapses)
            self.assertEqual(self.run_guard(service), 'released')
            self.assertEqual(service.sent, ['stopped'] * (relapses + 1))
            self.assertEqual(service.current, IDLE)

    def test_attempts_are_limited(self):
        for service in (Service(9), Service(ignore=True)):
            self.assertEqual(self.run_guard(service), 'gave up')
            self.assertEqual(service.sent, ['stopped'] * guard.ATTEMPTS)

    def test_no_request_unless_stale(self):
        for change in (dict(status=guard.STOPPED), dict(pin=1), dict(bap=1), dict(cache=1), dict(requests=8),
                       dict(target=guard.STARTED), dict(kls=0)):
            service = Service(state=dict(STALE, **change))
            self.assertEqual(self.run_guard(service), 'not needed')
            self.assertFalse(service.sent, change)

    def test_genuine_input_during_the_request(self):
        service = Service()

        def input_on():
            service.current.update(target=guard.STARTED, pin=1, cache=1)
        self.assertEqual(self.run_guard(service, input_on), 'restored')
        self.assertEqual(service.sent, ['stopped', 'started'])
        self.assertEqual(service.current['status'], guard.STARTED)


class Clock(unittest.TestCase):
    def test_date_correction_does_not_end_the_guard(self):
        date = [0]

        def jumping():
            date[0] += 40000000        # the date moves by more than a year at every look
            return date[0]
        service = Service()
        with patch.object(guard, 'Audio', lambda: service), patch.object(guard, 'post', service.post), \
                patch.object(guard.time, 'time', jumping):
            self.assertEqual(guard.guard(5, lambda *_: None), 'released')


class SafetyCounter(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.file = self.base / 'unfinished'

    def start(self, service, crash=False):
        log = self.base / 'log'
        log.unlink(missing_ok=True)
        real, opened = guard.os.open, open
        post = service.post

        def crashing(*args):
            post(*args)
            raise KeyboardInterrupt        # the unit restarts here, no cleanup runs
        with patch.object(guard, 'UNFINISHED', str(self.file)), patch.object(guard, 'Audio', lambda: service), \
                patch.object(guard, 'post', crashing if crash else post), patch.object(guard.sys, 'argv', ['x']), \
                patch.object(guard, 'now', lambda: service.now), patch.object(guard.time, 'sleep', service.sleep), \
                patch.object(guard.os, 'open', lambda p, *a: real(str(log) if p.startswith('/run/') else p, *a)), \
                patch.object(guard, 'open', lambda p, *a: opened('/dev/null' if p == '/proc/uptime' else p, *a), create=True), \
                patch.object(guard, 'print', lambda *a, **k: print(*a[1:], file=k['file']), create=True):
            class Row(str):
                def split(self):
                    return ['0']
            with patch.object(guard, 'open', lambda *a: type('F', (), {'read': lambda s: Row()})(), create=True):
                try:
                    guard.main()
                except KeyboardInterrupt:
                    pass
        return log.read_text()

    def test_success_leaves_no_mark(self):
        self.assertIn('result released', self.start(Service()))
        self.assertFalse(self.file.exists())

    def test_healthy_start_never_marks(self):
        self.assertIn('not needed', self.start(Service(state=IDLE)))
        self.assertFalse(self.file.exists())

    def test_two_crashes_switch_it_off(self):
        for count in (1, 2):
            self.start(Service(), crash=True)
            self.assertEqual(self.file.stat().st_size, count)
        service = Service()
        self.assertIn('switched off', self.start(service))
        self.assertFalse(service.sent)

    def test_success_after_one_crash_resets(self):
        self.start(Service(), crash=True)
        self.assertIn('result released', self.start(Service()))
        self.assertFalse(self.file.exists())


if __name__ == '__main__':
    unittest.main()
