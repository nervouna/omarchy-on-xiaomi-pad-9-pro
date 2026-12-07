#!/usr/bin/env python3
"""LoA USB-C sink request: ask for the sink role when the tablet is left as power
source towards a USB host (#142, #153).

After the Mac restarts, the ucsi-glink port sometimes stays power source while its
data role is device and the gadget is configured again: the tablet then feeds the
Mac and drains on the cable. Writing `sink` to the port's power_role as root swaps
it back (seen twice in a week). Why the role sticks is not known (vendor PD stack).

Every POLL s:
  - "stuck" = power_role is source, data_role is device, a UDC reads configured and
    no power test runs (/run/loa-powertest/active). An unreadable file or a value
    this code does not know is never stuck.
  - stuck for HOLD consecutive seconds -> write `sink` (one request).
  - at most MAX_REQUESTS per episode, any two at least SPACING s apart. An episode ends
    only when power_role reads sink, or when no UDC has read configured for DETACH
    consecutive seconds (a real detach). A shorter loss of the gadget (a failed request
    bouncing the link, the USB watchdog's mode cycle) does not refill the budget, and
    an unknown UDC reading does not count towards DETACH. After the last failed
    request: one log line, then quiet until the episode ends. A service restart starts
    a new budget (the count lives in memory).
  - each request is logged on one line, AFTER s later, with the state before and after.
    A write error is part of that line and counts as a request.
A real USB accessory makes the tablet data host: never stuck, it keeps supplying power.
No uevent is relied on: whether the typec class sends one here is not known.
"""
import os, time

POLL, HOLD, SPACING, AFTER, MAX_REQUESTS, DETACH = 5, 10, 30, 10, 3, 120
TYPEC = "/sys/class/typec/port0"
UDC = "/sys/class/udc"
POWERTEST = "/run/loa-powertest/active"
USB_ONLINE = "/sys/class/power_supply/usb/online"
BATTERY_STATUS = "/sys/class/power_supply/battery/status"
UNKNOWN = None
# Values of /sys/class/udc/*/state (usb_state_string() in the kernel).
UDC_STATES = {"not attached", "attached", "powered", "reconnecting", "unauthenticated",
              "default", "addressed", "configured", "suspended"}


def log(*a):
    print(*a, flush=True)


def rd(path):
    """-> the stripped contents, or UNKNOWN when the file cannot be read."""
    try:
        with open(path) as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return UNKNOWN


def current(raw, known):
    """'[source] sink' -> 'source'; UNKNOWN unless exactly one known value is bracketed
    and every listed value is known."""
    if raw is None:
        return UNKNOWN
    words = raw.split()
    picked = [w[1:-1] for w in words if w.startswith("[") and w.endswith("]")]
    names = [w.strip("[]") for w in words]
    if len(picked) != 1 or not names or any(n not in known for n in names):
        return UNKNOWN
    return picked[0]


class Sink:
    def __init__(self, typec=TYPEC, udc=UDC, powertest=POWERTEST, usb_online=USB_ONLINE,
                 battery_status=BATTERY_STATUS, clock=time.monotonic, write=None, log=log):
        self.typec, self.udc, self.powertest = typec, udc, powertest
        self.usb_online, self.battery_status = usb_online, battery_status
        self.clock, self.log = clock, log
        self.write = write or self.write_sink
        self.held_since = None      # start of the current run of stuck polls
        self.requests = 0           # requests in this episode
        self.last_request = None
        self.gave_up = False
        self.no_udc_since = None    # start of the current run of "no UDC configured" polls
        self.pending = []           # [due, number, before, result]: lines to log AFTER s on

    def power_role(self):
        return current(rd(os.path.join(self.typec, "power_role")), {"source", "sink"})

    def data_role(self):
        return current(rd(os.path.join(self.typec, "data_role")), {"host", "device"})

    def udc_configured(self):
        """-> True if a UDC reads configured, False if none does, UNKNOWN if any
        state cannot be read or is not a known one."""
        try:
            names = sorted(os.listdir(self.udc))
        except FileNotFoundError:
            return False
        except OSError:
            return UNKNOWN
        states = [rd(os.path.join(self.udc, n, "state")) for n in names]
        if any(s not in UDC_STATES for s in states):
            return UNKNOWN
        return "configured" in states

    def powertest_active(self):
        try:
            os.lstat(self.powertest)
            return True
        except FileNotFoundError:
            return False
        except OSError:
            return UNKNOWN

    def describe(self):
        return "power_role %s, data_role %s, udc configured %s, powertest %s, usb/online %s, battery %s" % (
            rd(os.path.join(self.typec, "power_role")), rd(os.path.join(self.typec, "data_role")),
            self.udc_configured(), self.powertest_active(), rd(self.usb_online),
            rd(self.battery_status))

    def write_sink(self):
        with open(os.path.join(self.typec, "power_role"), "w") as f:
            f.write("sink")

    def poll(self):
        now = self.clock()
        power, data = self.power_role(), self.data_role()
        udc, test = self.udc_configured(), self.powertest_active()

        if udc is False:
            if self.no_udc_since is None:
                self.no_udc_since = now
        else:                                        # configured, or unknown: in doubt,
            self.no_udc_since = None                 # the budget is not refilled
        detached = self.no_udc_since is not None and now - self.no_udc_since >= DETACH
        if power == "sink" or detached:              # the episode ends; the spacing
            self.requests, self.gave_up = 0, False   # still holds across episodes

        stuck = power == "source" and data == "device" and udc is True and test is False
        if not stuck:
            self.held_since = None
        elif self.held_since is None:
            self.held_since = now

        if stuck and now - self.held_since >= HOLD:
            spaced = self.last_request is None or now - self.last_request >= SPACING
            if self.requests < MAX_REQUESTS and spaced:
                self.request(now)
            elif self.requests >= MAX_REQUESTS and spaced and not self.gave_up:
                self.gave_up = True
                self.log("%d sink requests failed; quiet until the episode ends (%s)" % (
                    self.requests, self.describe()))

        for p in [p for p in self.pending if now >= p[0]]:
            self.pending.remove(p)
            self.log("sink request %d/%d: %s; before: %s; after %ds: %s" % (
                p[1], MAX_REQUESTS, p[3], p[2], AFTER, self.describe()))

    def request(self, now):
        before = self.describe()
        self.requests += 1
        self.last_request = now
        try:
            self.write()
            result = "written"
        except Exception as e:                       # EOPNOTSUPP or anything else
            result = "write failed (%s)" % e
        self.pending.append([now + AFTER, self.requests, before, result])


def main():
    s = Sink()
    log("loa-typec-sink: poll %ds, hold %ds, %d requests %ds apart per episode" % (
        POLL, HOLD, MAX_REQUESTS, SPACING))
    while True:
        try:
            s.poll()
        except Exception as e:
            log("poll failed:", e)
        time.sleep(POLL)


if __name__ == "__main__":
    main()
