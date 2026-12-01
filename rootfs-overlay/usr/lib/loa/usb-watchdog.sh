#!/bin/sh
# USB link watchdog (#72). The Mac's xHCI sometimes disables the port ("hardware port
# disabled") without anything reaching this side: the UDC stays "configured" and the
# Mac switches the port's USB2 transport off until it sees a new connection, which
# never comes. Detect it by pinging all nodes on usb0, and when the host that answered
# before stops answering, take the controller through the unplug path (mode none, then
# peripheral) so the host sees a fresh connection.
U=/sys/class/udc/a600000.dwc3
M=/sys/bus/platform/devices/a600000.ssusb/mode
CHG=/sys/devices/platform/soc/soc:mca_charge_interface
seen=0      # the host answered since the last (re)connect: never act on a silent host
miss=0
last=0
log() { echo "<5>loa-usb-watchdog: $*" > /dev/kmsg; }
self() { ip -6 -o addr show dev usb0 scope link 2>/dev/null | awk '{sub("/.*","",$4); print $4}'; }
while :; do
    sleep 20
    if [ "$(cat $U/state 2>/dev/null)" != configured ]; then seen=0; miss=0; continue; fi
    me=$(self)
    if ping -6 -c3 -i0.3 -W1 ff02::1%usb0 2>/dev/null | grep "bytes from" | grep -qv "from $me"; then
        seen=1; miss=0; continue
    fi
    [ $seen = 1 ] || continue
    miss=$((miss + 1))
    [ $miss -ge 3 ] || continue
    now=$(date +%s)
    # Not during an update trial, not while a power-test block has the input cut, at most every 2 min.
    [ -e /var/lib/loa-update/pending ] && continue
    [ "$(cat $CHG/suspend_status 2>/dev/null)" = 1 ] && continue
    [ $((now - last)) -ge 120 ] || continue
    log "host stopped answering on usb0 with the UDC configured: reconnecting"
    echo none > $M; sleep 3; echo peripheral > $M
    last=$now; seen=0; miss=0
done
