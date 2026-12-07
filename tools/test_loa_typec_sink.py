#!/usr/bin/env python3
"""Tests for rootfs-overlay/usr/lib/loa/loa-typec-sink.py with fake sysfs trees.

    python3 -m unittest tools/test_loa_typec_sink.py     (from the repository root)
"""
import errno
import importlib.util
import os
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "loa_typec_sink", os.path.join(HERE, "..", "rootfs-overlay", "usr", "lib", "loa", "loa-typec-sink.py"))
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

SOURCE, SINK = "[source] sink", "source [sink]"
DEVICE, HOST = "host [device]", "[host] device"


class Tablet:
    """A fake sysfs tree, a clock and a write seam that records calls."""

    def __init__(self, test):
        self.root = tempfile.mkdtemp()
        test.addCleanup(shutil.rmtree, self.root)
        self.typec = os.path.join(self.root, "typec")
        self.udc = os.path.join(self.root, "udc")
        self.powertest = os.path.join(self.root, "run", "active")
        os.makedirs(self.typec)
        os.makedirs(os.path.dirname(self.powertest))
        self.set("power_role", SOURCE)
        self.set("data_role", DEVICE)
        self.set_udc("configured")
        self.now = 0.0
        self.writes = []
        self.lines = []
        self.error = None          # an exception the write raises
        self.fixes = False         # a write turns the role to sink
        self.sink = S.Sink(typec=self.typec, udc=self.udc, powertest=self.powertest,
                           usb_online=os.path.join(self.root, "online"),
                           battery_status=os.path.join(self.root, "status"),
                           clock=lambda: self.now, write=self.write, log=self.lines.append)

    def set(self, name, value):
        with open(os.path.join(self.typec, name), "w") as f:
            f.write(value + "\n")

    def set_udc(self, state, name="a600000.usb"):
        d = os.path.join(self.udc, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "state"), "w") as f:
            f.write(state + "\n")

    def test_on(self, on=True):
        if on:
            open(self.powertest, "w").close()
        elif os.path.exists(self.powertest):
            os.unlink(self.powertest)

    def write(self):
        self.writes.append(self.now)
        if self.error:
            raise self.error
        if self.fixes:
            self.set("power_role", SINK)

    def run(self, seconds):
        """Poll every POLL s for `seconds` (the first poll at the current time)."""
        end = self.now + seconds
        while self.now <= end:
            self.sink.poll()
            self.now += S.POLL


class Invariant1Conditions(unittest.TestCase):
    """A sink request only after 10 s of: source, device, a configured UDC, no power test."""

    def test_stuck_state_gets_exactly_one_write_after_10s(self):
        t = Tablet(self)
        t.fixes = True
        t.run(5)
        self.assertEqual(t.writes, [])
        t.run(120)
        self.assertEqual(t.writes, [10.0])

    def test_data_host_never_gets_a_write(self):
        t = Tablet(self)
        t.set("data_role", HOST)
        t.run(300)
        self.assertEqual(t.writes, [])

    def test_accessory_plugged_in_mid_hold_resets_it(self):
        t = Tablet(self)
        t.run(5)                       # polls at 0, 5
        t.set("data_role", HOST)       # an accessory: the tablet is data host
        t.run(0)                       # poll at 10: no write
        t.set("data_role", DEVICE)
        t.run(5)                       # polls at 15, 20
        self.assertEqual(t.writes, [])
        t.run(5)                       # poll at 25: 10 s held again
        self.assertEqual(t.writes, [25.0])

    def test_data_role_turns_host_on_the_poll_the_write_is_due(self):
        t = Tablet(self)
        t.run(5)
        t.set("data_role", HOST)
        t.run(60)
        self.assertEqual(t.writes, [])

    def test_power_test_in_progress_never_gets_a_write(self):
        t = Tablet(self)
        t.test_on()
        t.run(300)
        self.assertEqual(t.writes, [])

    def test_power_test_starting_mid_hold_blocks_the_write(self):
        t = Tablet(self)
        t.run(5)
        t.test_on()
        t.run(60)
        self.assertEqual(t.writes, [])
        t.test_on(False)
        t.run(5)
        self.assertEqual(t.writes, [])
        t.run(5)
        self.assertEqual(len(t.writes), 1)

    def test_udc_drop_for_one_poll_restarts_the_hold(self):
        t = Tablet(self)
        t.run(0)                       # 0
        t.set_udc("suspended")
        t.run(0)                       # 5
        t.set_udc("configured")
        t.run(5)                       # 10, 15
        self.assertEqual(t.writes, [])
        t.run(5)                       # 20
        self.assertEqual(t.writes, [20.0])

    def test_unknown_second_udc_blocks_a_configured_one(self):
        for other in ("0-another", "z-another"):           # before and after it in sort order
            with self.subTest(other=other):
                t = Tablet(self)
                t.set_udc("weird", name=other)
                t.run(300)
                self.assertEqual(t.writes, [])

    def test_any_configured_udc_counts(self):
        t = Tablet(self)
        t.set_udc("not attached", name="another")
        t.run(10)
        self.assertEqual(t.writes, [10.0])

    def test_unreadable_or_unknown_values_never_get_a_write(self):
        cases = [
            lambda t: os.unlink(os.path.join(t.typec, "power_role")),
            lambda t: os.unlink(os.path.join(t.typec, "data_role")),
            lambda t: t.set("power_role", "source"),               # no bracket
            lambda t: t.set("power_role", "[source] [sink]"),
            lambda t: t.set("power_role", "[source] dual"),
            lambda t: t.set("power_role", ""),
            lambda t: t.set("data_role", "host device"),
            lambda t: t.set("data_role", "[device] otg"),
            lambda t: t.set_udc("weird"),
            lambda t: os.unlink(os.path.join(t.udc, "a600000.usb", "state")),
            lambda t: shutil.rmtree(t.udc),
        ]
        for i, breaks in enumerate(cases):
            with self.subTest(case=i):
                t = Tablet(self)
                breaks(t)
                t.run(300)
                self.assertEqual(t.writes, [])

    def test_unreadable_powertest_path_never_gets_a_write(self):
        t = Tablet(self)
        t.sink.powertest = os.path.join(t.typec, "power_role", "x")   # ENOTDIR, not ENOENT
        t.run(300)
        self.assertEqual(t.writes, [])


class Invariant2Episodes(unittest.TestCase):
    """At most 3 requests per episode, 30 s apart; one give-up line; reset when it ends."""

    def test_role_that_stays_source_gets_3_writes_then_none_until_the_episode_ends(self):
        t = Tablet(self)
        t.run(600)
        self.assertEqual(t.writes, [10.0, 40.0, 70.0])
        gave_up = [l for l in t.lines if "quiet until the episode ends" in l]
        self.assertEqual(len(gave_up), 1)
        t.set("power_role", SINK)      # the episode ends
        t.run(0)
        t.set("power_role", SOURCE)    # and a new one starts
        t.run(60)
        self.assertEqual(len(t.writes), 5)

    def test_udc_no_longer_configured_ends_the_episode(self):
        t = Tablet(self)
        t.run(300)
        self.assertEqual(len(t.writes), 3)
        t.set_udc("not attached")
        t.run(0)
        t.set_udc("configured")
        t.run(10)
        self.assertEqual(len(t.writes), 4)

    def test_unknown_values_do_not_end_the_episode(self):
        t = Tablet(self)
        t.run(300)
        t.set("power_role", "[sink")   # unknown: not the end of the episode
        t.set_udc("weird")
        t.run(0)
        t.set("power_role", SOURCE)
        t.set_udc("configured")
        t.run(300)
        self.assertEqual(len(t.writes), 3)

    def test_count_survives_a_power_test_and_an_accessory_between_requests(self):
        t = Tablet(self)
        t.run(10)                      # request 1 at 10
        t.test_on()
        t.run(60)
        t.test_on(False)
        t.set("data_role", HOST)
        t.run(60)
        t.set("data_role", DEVICE)
        t.run(600)
        self.assertEqual(t.writes, [10.0, 155.0, 185.0])   # 155: stuck again since 145

    def test_spacing_holds_across_an_episode_boundary(self):
        t = Tablet(self)
        t.run(10)                      # request at 10
        t.set_udc("not attached")      # e.g. the watchdog's mode cycle: the episode ends
        t.run(0)                       # 15
        t.set_udc("configured")
        t.run(30)                      # 20 .. 50: held from 20, spaced from 10
        self.assertEqual(t.writes, [10.0, 40.0])

    def test_one_line_per_request_with_before_and_after(self):
        t = Tablet(self)
        t.fixes = True
        t.run(30)
        reqs = [l for l in t.lines if l.startswith("sink request")]
        self.assertEqual(len(reqs), 1)
        self.assertIn("before: power_role [source] sink", reqs[0])
        self.assertIn("after 10s: power_role source [sink]", reqs[0])


class Invariant3WriteErrors(unittest.TestCase):
    """A write error is logged, counted, and neither stops the service nor speeds it up."""

    def test_write_error_is_counted_and_logged(self):
        t = Tablet(self)
        t.error = OSError(errno.EOPNOTSUPP, os.strerror(errno.EOPNOTSUPP))
        t.run(600)
        self.assertEqual(t.writes, [10.0, 40.0, 70.0])
        reqs = [l for l in t.lines if l.startswith("sink request")]
        self.assertEqual(len(reqs), 3)
        self.assertTrue(all("write failed" in l for l in reqs))

    def test_other_errors_are_counted_too(self):
        t = Tablet(self)
        t.error = ValueError("odd")
        t.run(600)
        self.assertEqual(len(t.writes), 3)

    def test_default_write_error_is_caught(self):
        t = Tablet(self)
        t.sink.write = t.sink.write_sink
        p = os.path.join(t.typec, "power_role")
        os.unlink(p)
        os.makedirs(p)                 # opening it for writing fails with EISDIR
        t.sink.power_role = lambda: "source"
        t.run(600)
        self.assertEqual(t.sink.requests, 3)
        self.assertEqual(len([l for l in t.lines if "write failed" in l]), 3)


if __name__ == "__main__":
    unittest.main()
