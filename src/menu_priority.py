"""Let the menu run ahead of the services that are still starting. Python 2.7, needs root on the unit.

For about a minute after a start the event thread of the menu waits for a processor behind them.
Real time priority 1 ends that. The compositor has 2 and stays ahead. Any error leaves the unit as is.
"""
from __future__ import print_function
import ctypes
import os
import sys
import time

JAVA = '/lge/hmi/jvm/bin/java'
THREAD = 'UI-Thread'
SCHED_RR = 2
RESET_ON_FORK = 0x40000000  # Threads that the menu starts keep the ordinary policy.
PRIORITY = 1
WAIT = 120
LOG = '/run/menu-priority.log'


def now():
    """Seconds since boot. The unit corrects its date while this runs."""
    return os.times()[4]


def text(path):
    try:
        with open(path) as f:
            return f.read()
    except (IOError, OSError):
        return ''


def find(proc='/proc'):
    """The event thread of the menu. HMI+ also starts a short Java process that has no such thread."""
    for pid in os.listdir(proc):
        if pid.isdigit() and text('%s/%s/cmdline' % (proc, pid)).split('\0')[0] == JAVA:
            folder = '%s/%s/task' % (proc, pid)
            try:
                threads = os.listdir(folder)
            except OSError:
                continue
            for thread in threads:
                if text('%s/%s/comm' % (folder, thread)).strip() == THREAD:
                    return int(thread)
    return None


def policy(thread):
    return ctypes.CDLL('libc.so.6').sched_getscheduler(thread) & ~RESET_ON_FORK


def prefer(thread):
    libc = ctypes.CDLL('libc.so.6', use_errno=True)
    if libc.sched_setscheduler(thread, SCHED_RR | RESET_ON_FORK, ctypes.byref(ctypes.c_int(PRIORITY))):
        raise OSError(ctypes.get_errno(), 'sched_setscheduler')
    if policy(thread) != SCHED_RR:
        raise OSError(0, 'The policy did not change')


def main():
    end = now() + WAIT
    thread = find()
    while thread is None and now() < end:
        time.sleep(.5)
        thread = find()
    if thread is None:
        return 'no menu'
    prefer(thread)
    return 'real time for thread %d' % thread


if __name__ == '__main__':
    try:
        result = main()
    except Exception as err:
        result = '%s %s' % (type(err).__name__, err)
    fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    os.write(fd, ('%s %s\n' % (text('/proc/uptime').split()[0], result)).encode('ascii', 'replace'))
    os.close(fd)
