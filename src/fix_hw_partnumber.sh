#!/bin/sh
# USB entry for the MOI3 factory update menu.
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP
umask 077
USB=
for part in /tmp/USB/PORT*/PART*; do
    [ -f "$part/MOI3-FIXES/installer.py" ] || continue
    [ -z "$USB" ] || exit 0
    USB=$part
done
[ -n "$USB" ] || exit 0
grep -Fq " $USB " /proc/mounts || exit 0
DIR=$USB/MOI3-FIXES
echo 'NOT FINISHED: check the log.' >"$DIR/result.txt" || exit 0
for conflict in HMI+ SIMPLENAV CARPLAY-ALTITUDE HMI_PLUS_RECOVERY.txt emergency_enter.conf; do
    if [ -e "$USB/$conflict" ]; then
        echo "FAILED: conflicting kit $conflict" >"$DIR/result.txt"
        exit 0
    fi
done
verify() {
    sum=$(sha256sum "$DIR/$1") || exit 0
    if [ "${sum%% *}" != "$2" ]; then
        echo "FAILED: $1 checksum mismatch" >"$DIR/result.txt"
        exit 0
    fi
}
verify installer.py @INSTALLER@
verify simplenav.py @SIMPLENAV@
verify carplay.py @CARPLAY@
verify launcher.py @LAUNCHER@
verify reconnect.py @RECONNECT@
verify mute_guard.py @MUTE_GUARD@
verify menu.py @MENU@
verify menu_priority.py @MENU_PRIORITY@
n=1
while [ -e "$DIR/log-$n.txt" ]; do n=$((n+1)); done
log=$DIR/log-$n.txt
python2.7 -E -s -B "$DIR/installer.py" "$DIR" >"$log" 2>&1 </dev/null
echo "exit code $?" >>"$log"
sync
exit 0
