#!/usr/bin/env python3
"""Tests for rootfs-overlay/usr/lib/loa/loa-sleepd.py: the main loop, driven with fake
sysfs files in a temporary directory, a fake clock and a fake kernel. No device needed.

    python3 -m unittest tools/test_loa_sleepd.py     (from the repository root)
"""
import errno
import importlib.util
import os
import shutil
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "loa_sleepd", os.path.join(HERE, "..", "rootfs-overlay", "usr", "lib", "loa", "loa-sleepd.py"))
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)

# Every path the daemon reads or writes; each one is redirected into the temp directory.
PATHS = ["DPMS", "USB_ONLINE", "NOSLEEP", "UDC", "POWER", "BATTERY", "RTC_ALARM",
         "RADIOS_OFF", "WS", "IIO", "ADC_DRV"]


class Stop(Exception):
    pass


class Loop(unittest.TestCase):
    """One instance runs D.main() until self.end, applying scheduled events on the way."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = lambda *a: os.path.join(self.tmp, *a)
        paths = {"DPMS": p("dpms"), "USB_ONLINE": p("usb_online"), "NOSLEEP": p("loa-nosleep"),
                 "UDC": p("udc") + "/", "POWER": p("power") + "/", "BATTERY": p("battery") + "/",
                 "RTC_ALARM": p("wakealarm"), "RADIOS_OFF": p("radios-off"), "WS": p("ws"),
                 "IIO": p("iio") + "/", "ADC_DRV": p("adc")}
        self.assertEqual(sorted(paths), sorted(PATHS))
        for name, value in paths.items():
            self.patch(name, value)
        for d in ("udc/a600000.dwc3", "power/suspend_stats", "battery", "iio"):
            os.makedirs(p(d))
        self.put("dpms", "Off")
        self.put("usb_online", "0")
        self.put("udc/a600000.dwc3/state", "not attached")
        self.put("battery/capacity", "80")
        self.put("battery/status", "Discharging")
        for f in ("state", "mem_sleep", "pm_debug_messages", "pm_wakeup_irq",
                  "suspend_stats/last_failed_dev", "suspend_stats/last_failed_step"):
            self.put("power/" + f, "")
        self.put("power/suspend_stats/success", "0")

        self.t = 0.0
        self.end = 600
        self.events = []          # (time, fn), applied inside the fake sleep
        self.on_sleep = {}        # seconds -> list of one-shot fns, run inside that sleep
        self.attempts = []        # times of writes to POWER/state
        self.off_at_attempt = []  # radios off at each write to POWER/state
        self.on_attempt = {}      # attempt number (1-based) -> fn, run after the kernel answers
        self.refuse = False       # the kernel refuses even without a host
        self.cmds = []
        self.logs = []
        self.ticks = []           # (time, radios off) at the start of every loop tick
        self.violations = []

        real_open = open

        def guarded_open(path, *a, **k):
            if not os.path.abspath(path).startswith(self.tmp + os.sep):
                raise AssertionError("daemon opened %s outside the fixture" % path)
            return real_open(path, *a, **k)

        def fake_run(cmd, **k):
            self.cmds.append(list(cmd))
            return types.SimpleNamespace(returncode=1, stdout="", stderr="")

        real_wr = D.wr

        def wr(path, value):
            if path == D.POWER + "state":
                self.kernel_suspend()
            else:
                real_wr(path, value)

        self.patch("open", guarded_open)
        self.patch("subprocess", types.SimpleNamespace(run=fake_run))
        self.patch("clock", lambda: self.t)
        self.patch("sleep", self.fake_sleep)
        self.patch("log", lambda *a: self.logs.append(" ".join(str(x) for x in a)))
        self.patch("wr", wr)
        m = mock.patch.object(D.os, "sync", lambda: None)
        m.start()
        self.addCleanup(m.stop)

    def patch(self, name, value):
        m = mock.patch.object(D, name, value, create=True)
        m.start()
        self.addCleanup(m.stop)

    def put(self, rel, value):
        with open(os.path.join(self.tmp, rel), "w") as f:
            f.write(value)

    def gadget(self, state):
        self.put("udc/a600000.dwc3/state", state)

    def configured(self):
        try:
            with open(os.path.join(self.tmp, "udc/a600000.dwc3/state")) as f:
                return f.read().strip() == "configured"
        except OSError:
            return False

    def radios_off(self):
        return os.path.exists(D.RADIOS_OFF)

    def at(self, when, fn):
        self.events.append((when, fn))

    def fake_sleep(self, secs):
        if secs == 1:                                   # the main loop's tick
            off = self.radios_off()
            self.ticks.append((self.t, off))
            if self.configured() and off:
                self.violations.append("radios off at %.0f with the gadget configured" % self.t)
        self.t += secs
        for fn in self.on_sleep.pop(secs, []):
            fn()
        due = sorted((e for e in self.events if e[0] <= self.t), key=lambda e: e[0])
        self.events = [e for e in self.events if e[0] > self.t]
        for _, fn in due:
            fn()
        if self.t >= self.end:
            raise Stop

    def kernel_suspend(self):
        self.attempts.append(self.t)
        try:
            self.kernel_answer()
        finally:
            fn = self.on_attempt.pop(len(self.attempts), None)
            if fn:
                fn()

    def kernel_answer(self):
        self.off_at_attempt.append(self.radios_off())
        if self.configured():
            self.violations.append("suspend attempt at %.0f with the gadget configured" % self.t)
        if self.configured() or self.refuse:
            self.put("power/suspend_stats/last_failed_dev", "a600000.dwc3")
            self.put("power/suspend_stats/last_failed_step", "prepare")
            raise OSError(errno.EBUSY, "Device or resource busy")
        with open(os.path.join(self.tmp, "power/suspend_stats/success")) as f:
            n = int(f.read())
        self.put("power/suspend_stats/success", str(n + 1))
        # A stray wake: monotonic time stops while asleep, so the clock does not move.

    def run_loop(self):
        try:
            D.main()
        except Stop:
            pass
        self.assertEqual(self.violations, [])

    def radios_on_during(self, start, stop):
        return all(not off for t, off in self.ticks if start < t < stop)




class GadgetBlocksSuspend(Loop):
    """Invariant 1: while a UDC reads `configured`, no suspend attempt and the radios on."""

    def test_actors_interleaved(self):
        self.put("usb_online", "1")
        self.gadget("configured")
        self.at(20, lambda: self.put("usb_online", "0"))      # charger input cut, still on the host
        self.at(60, lambda: self.put("loa-nosleep", ""))     # USB watchdog or usb-revive
        self.at(90, lambda: os.unlink(D.NOSLEEP))
        self.at(120, lambda: self.put("dpms", "On"))
        self.at(130, lambda: self.put("dpms", "Off"))
        self.at(200, lambda: self.put("usb_online", "1"))
        self.at(230, lambda: self.put("usb_online", "0"))
        self.at(300, lambda: self.gadget("not attached"))    # host gone
        self.end = 400
        self.run_loop()
        self.assertFalse(any(a < 300 for a in self.attempts), self.attempts)
        self.assertFalse(any(off for t, off in self.ticks if t < 300))
        self.assertTrue(self.attempts, "never suspended after the host went away")
        gadget_logs = [l for l in self.logs if "gadget" in l]
        self.assertEqual(len(gadget_logs), 2, self.logs)      # once per screen-off period

    def test_host_during_resleep(self):
        # A stray wake leaves the radios off for RESLEEP; the host configures the gadget then.
        self.on_attempt[1] = lambda: (self.at(self.t + 5, lambda: self.gadget("configured")),
                                      self.at(self.t + 70, lambda: self.gadget("not attached")))
        self.end = 120
        self.run_loop()
        first = self.attempts[0]
        self.assertTrue(self.radios_on_during(first + 5, first + 70))
        self.assertFalse(any(first < a <= first + 70 for a in self.attempts), self.attempts)

    def test_host_after_one_refusal(self):
        # A refusal leaves the radios off for BUSY_RETRY; the host configures the gadget then.
        self.refuse = True

        def host():
            self.refuse = False
            self.at(self.t + 5, lambda: self.gadget("configured"))
            self.at(self.t + 70, lambda: self.gadget("not attached"))
        self.on_attempt[1] = host
        self.end = 120
        self.run_loop()
        first = self.attempts[0]
        self.assertTrue(self.radios_on_during(first + 5, first + 70))
        self.assertFalse(any(first < a <= first + 70 for a in self.attempts), self.attempts)

    def test_host_during_settle_before_suspend(self):
        # The host configures the gadget in the seconds stop_radios() waits before the write.
        self.on_sleep[3] = [lambda: self.gadget("configured")]
        self.end = 60
        self.run_loop()
        self.assertEqual(self.attempts, [])
        self.assertFalse(self.radios_off())


class RefusalBackOff(Loop):
    """Invariant 2: after 3 refusals in a row the radios come back on, then 300 s between tries."""

    def gaps(self):
        return [b - a for a, b in zip(self.attempts, self.attempts[1:])]

    def test_back_off_after_three_refusals(self):
        self.refuse = True
        self.end = 1300
        self.run_loop()
        gaps = self.gaps()
        self.assertGreaterEqual(len(gaps), 4, self.attempts)
        self.assertLess(gaps[0], 300)
        self.assertLess(gaps[1], 300)
        for g in gaps[2:]:
            self.assertGreaterEqual(g, 300, self.attempts)
        self.assertTrue(all(self.off_at_attempt), "radios not stopped before every attempt")
        for a, b in zip(self.attempts[2:], self.attempts[3:]):
            self.assertTrue(self.radios_on_during(a, b - 3), (a, b, self.ticks))
        back_on = [l for l in self.logs if "refused" in l and "radios on" in l]
        self.assertEqual(len(back_on), len(self.attempts) - 2, self.logs)

    def test_screen_on_resets_the_count(self):
        self.refuse = True
        self.on_attempt[3] = lambda: (self.at(self.t + 10, lambda: self.put("dpms", "On")),
                                      self.at(self.t + 20, lambda: self.put("dpms", "Off")))
        self.end = 200
        self.run_loop()
        gaps = self.gaps()
        self.assertGreaterEqual(len(gaps), 4, self.attempts)
        self.assertLess(gaps[2], 300)        # the next period starts after GRACE
        self.assertLess(gaps[3], 300)        # and its first refusal waits the short retry

    def test_successful_suspend_resets_the_count(self):
        self.refuse = True

        def succeed():
            self.refuse = False
        def refuse_again():
            self.refuse = True
        self.on_attempt[3] = succeed
        self.on_attempt[4] = refuse_again
        self.end = 600
        self.run_loop()
        gaps = self.gaps()
        self.assertGreaterEqual(len(gaps), 5, self.attempts)
        self.assertGreaterEqual(gaps[2], 300)
        self.assertLess(gaps[3], 300)        # re-sleep after the successful suspend
        self.assertLess(gaps[4], 300)        # count restarted: short retry

    def test_blockers_inside_the_back_off_do_not_shorten_it(self):
        self.refuse = True

        def blockers():
            t = self.t
            self.at(t + 100, lambda: self.put("loa-nosleep", ""))
            self.at(t + 150, lambda: os.unlink(D.NOSLEEP))
            self.at(t + 160, lambda: self.gadget("configured"))
            self.at(t + 200, lambda: self.gadget("not attached"))
        self.on_attempt[3] = blockers
        self.end = 800
        self.run_loop()
        third = self.attempts[2]
        self.assertGreaterEqual(self.attempts[3] - third, 300, self.attempts)


class Unchanged(Loop):
    """Invariant 3: on battery with no host, GRACE, RESLEEP and the 3 % power-off as before."""

    def baseline(self):
        self.at(100, lambda: self.put("battery/capacity", "3"))
        self.end = 300
        self.run_loop()
        self.assertGreaterEqual(len(self.attempts), 2, self.attempts)
        first, second = self.attempts[:2]
        # The screen is off from the first tick (t=1); stop_radios() then waits 3 s.
        self.assertGreaterEqual(first - 1, D.GRACE)
        self.assertLessEqual(first - 1, D.GRACE + 3 + 1)
        self.assertGreaterEqual(second - first, D.RESLEEP)
        self.assertLessEqual(second - first, D.RESLEEP + 1)
        self.assertIn(["systemctl", "poweroff"], self.cmds)
        self.assertFalse(any(a > 100 for a in self.attempts), self.attempts)

    def test_gadget_not_attached(self):
        self.baseline()

    def test_gadget_suspended(self):
        self.gadget("suspended")
        self.baseline()

    def test_no_udc_directory(self):
        shutil.rmtree(os.path.join(self.tmp, "udc"))
        self.baseline()

    def test_empty_udc_directory(self):
        shutil.rmtree(os.path.join(self.tmp, "udc", "a600000.dwc3"))
        self.baseline()

    def test_unreadable_state(self):
        os.unlink(os.path.join(self.tmp, "udc", "a600000.dwc3", "state"))
        os.mkdir(os.path.join(self.tmp, "udc", "a600000.dwc3", "state"))
        self.baseline()


if __name__ == "__main__":
    unittest.main()
