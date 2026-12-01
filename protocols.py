"""
protocols.py

Automated voltage protocols: the linear ramp and the rectangular pulse.
This file has no window code in it. The window starts a protocol and
listens for updates.

A protocol runs on its own thread, so the window stays responsive and the
Abort button always works.
"""

import time
from PyQt6.QtCore import QThread, pyqtSignal

# Steps closer together than this can't be timed reliably in software
MIN_STEP_MS = 1.0


def ramp_levels(start_mv, end_mv, steps):
    # A list of voltages spaced evenly from start to end, both included
    return [start_mv + (end_mv - start_mv) * i / (steps - 1) for i in range(steps)]


def step_levels(start_mv, end_mv, step_mv):
    # Voltages that climb (or fall) by step_mv at a time from start to end.
    # If the last step doesn't land exactly on end, the end value is added.
    if start_mv == end_mv:
        return [start_mv]
    direction = 1 if end_mv > start_mv else -1
    full_steps = int(abs(end_mv - start_mv) // step_mv)
    levels = [start_mv + direction * step_mv * i for i in range(full_steps + 1)]
    if levels[-1] != end_mv:
        levels.append(end_mv)
    return levels


def check_ramp(steps, duration_ms):
    # Returns a message if this ramp can't be run, or None if it's fine
    if steps < 2:
        return "A ramp needs at least 2 steps."
    if duration_ms / steps < MIN_STEP_MS:
        return (f"Too many steps for this duration. "
                f"Each step needs at least {MIN_STEP_MS:g} ms.")
    return None


def pulse_segments(base_mv, pulse_mv, before_ms, width_ms, after_ms, repeats):
    # The whole pulse protocol as a list of (voltage, how long to hold it).
    # Baseline first, then each pulse followed by baseline again. The last
    # baseline is where the voltage stays when it's all done.
    segments = [(base_mv, before_ms)]
    for _ in range(repeats):
        segments.append((pulse_mv, width_ms))
        segments.append((base_mv, after_ms))
    return segments


def check_pulse(width_ms, after_ms, repeats):
    # Returns a message if this pulse can't be run, or None if it's fine
    if width_ms < MIN_STEP_MS:
        return f"The pulse needs to be at least {MIN_STEP_MS:g} ms wide."
    if repeats > 1 and after_ms < MIN_STEP_MS:
        return (f"Repeated pulses need a gap of at least {MIN_STEP_MS:g} ms "
                "between them.")
    return None


class SegmentRunner(QThread):
    # Sent after every segment starts: seconds since the protocol began,
    # and the mV we set
    progress = pyqtSignal(float, float)
    # Sent once at the end: True if it ran all the way through
    done = pyqtSignal(bool)

    def __init__(self, daq, segments):
        super().__init__()
        self.daq = daq
        self.segments = segments   # list of (mv, hold_ms)
        self.stop_requested = False
        self.error = None

    def request_stop(self):
        # Called from the window (the Abort button)
        self.stop_requested = True

    def wait_until(self, target):
        # Sleep until the target time. Returns False if we were told to stop.
        while True:
            if self.stop_requested:
                return False
            remaining = target - time.perf_counter()
            if remaining <= 0:
                return True
            time.sleep(min(remaining, 0.005))

    def run(self):
        completed = False
        try:
            begin = time.perf_counter()
            completed = True
            elapsed = 0.0
            for mv, hold_ms in self.segments:
                # Aim for exact times (not "wait a bit after the last one"),
                # so small delays don't add up
                if not self.wait_until(begin + elapsed):
                    completed = False
                    break
                actual = self.daq.set_voltage(mv)
                self.progress.emit(time.perf_counter() - begin, actual)
                elapsed += hold_ms / 1000.0
            if completed:
                # The last level is held for its full time too
                completed = self.wait_until(begin + elapsed)
        except Exception as e:
            self.error = str(e)
            completed = False
        self.done.emit(completed)


class RampRunner(SegmentRunner):
    # A ramp is just a lot of equal-length segments
    def __init__(self, daq, levels, step_ms):
        super().__init__(daq, [(mv, step_ms) for mv in levels])