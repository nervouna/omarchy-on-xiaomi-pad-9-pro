#!/bin/sh
# USB link watchdog (#72). The Mac's xHCI sometimes disables the port ("hardware port
# disabled") without anything reaching this side: the UDC stays "configured" (after
# hours it can end up in "default") and the Mac switches the port's USB2 transport off
# until it sees a new connection, which never comes. Detect it by pinging all nodes on
# usb0, and when the host that answered before stops answering, take the controller
# through the unplug path (mode none, then peripheral) so the host sees a fresh
# connection. The cycle leaves a power test's charger-input cut in place.
U=/sys/class/udc/a600000.dwc3
M=/sys/bus/platform/devices/a600000.ssusb/mode
seen=0      # a host answered on this cable: never act for a host that never answered
miss=0
last=0
log() { echo "<5>loa-usb-watchdog: $*" > /dev/kmsg; }
self() { ip -6 -o addr show dev usb0 scope link 2>/dev/null | awk '{sub("/.*","",$4); print $4}'; }
while :; do
    sleep 20
    case "$(cat $U/state 2>/dev/null)" in
        configured|default) ;;
        suspended) miss=0; continue ;;              # host asleep: leave it alone
        *) seen=0; miss=0; continue ;;              # no cable or no host
    esac
    me=$(self)
    if ping -6 -c3 -i0.3 -W1 ff02::1%usb0 2>/dev/null | grep "bytes from" | grep -qv "from $me"; then
        seen=1; miss=0; continue
    fi
    [ $seen = 1 ] || continue
    miss=$((miss + 1))
    [ $miss -ge 3 ] || continue
    now=$(date +%s)
    [ -e /var/lib/loa-update/pending ] && continue  # an update trial owns the tablet
    [ $((now - last)) -ge 120 ] || continue
    log "host stopped answering on usb0 (UDC $(cat $U/state)): reconnecting"
    echo none > $M; sleep 3; echo peripheral > $M
    last=$now; miss=0
done
