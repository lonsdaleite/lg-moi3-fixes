"""Install the eCall mute guard and start it from the factory HMI launcher."""
import os

import launcher
import mute_guard

# The guard reads fixed addresses, so it needs one of these exact pairs of files.
BUILDS = mute_guard.BUILDS


def supported(app):
    return any(all(os.path.isfile(p) and app.digest(p) == want for p, want in build.items()) for build in BUILDS)


def clear():
    if os.path.lexists(mute_guard.UNFINISHED):
        os.unlink(mute_guard.UNFINISHED)


SCRIPT = launcher.Script(b'RECONNECT', 'mute_guard.py', 'lg-moi3-mute-guard', ('Nice=3', 'RuntimeMaxSec=90s'),
                         supported, lambda: mute_guard.unfinished() >= mute_guard.LIMIT, clear)
