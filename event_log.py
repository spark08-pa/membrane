"""
event_log.py

Saves a record of everything the program does to a CSV file. A CSV is a
plain text file where each line is one row of a spreadsheet, so it opens
in Excel, Numbers or Google Sheets.

A new file is made every time the program starts. They go in a folder called
"Membrane Logs" inside your Documents folder. If that can't be made, they go
in a "logs" folder next to this code. Every voltage the program sends to the
card gets one row.
"""

import csv
import threading
import time
from datetime import datetime
from pathlib import Path

COLUMNS = [
    "time",                # date and time, to the millisecond
    "seconds_since_start", # seconds since the program opened
    "event",               # "set" for a voltage, "note" for everything else
    "voltage_mv",          # millivolts we asked the cell for
    "card_volts",          # volts the card was told to send
    "gain_mv_per_v",       # amplifier gain setting we used for the math
    "status",              # simulated, ok, or FAILED
    "note",                # extra text, like "ABORT" or "Ramp started"
]


def default_folders():
    # Where to try saving logs, in order
    return [Path.home() / "Documents" / "Membrane Logs",
            Path(__file__).parent / "logs"]


class EventLogger:
    def __init__(self, folder=None):
        # Ramps write from a second thread, so a lock keeps rows from mixing
        self.lock = threading.Lock()
        self.start_time = time.monotonic()
        self.file = None
        self.writer = None
        self.path = None
        self.error = None

        folders = [Path(folder)] if folder else default_folders()
        for candidate in folders:
            try:
                candidate.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                path = candidate / f"voltage_log_{stamp}.csv"
                self.file = open(path, "w", newline="", encoding="utf-8")
                self.path = path
                self.writer = csv.writer(self.file)
                self.writer.writerow(COLUMNS)
                self.file.flush()
                self.error = None
                break
            except OSError as e:
                # Try the next folder. If none work, the program keeps
                # going without a log and the window says so.
                self.error = str(e)
                self.file = None
                self.writer = None
                self.path = None

    def write_row(self, event, voltage_mv="", card_volts="", gain="", status="", note=""):
        if self.writer is None:
            return
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        seconds = f"{time.monotonic() - self.start_time:.3f}"
        with self.lock:
            try:
                self.writer.writerow(
                    [now, seconds, event, voltage_mv, card_volts, gain, status, note])
                # Save to disk right away, so a crash doesn't lose the last rows
                self.file.flush()
            except (OSError, ValueError) as e:
                self.error = str(e)
                self.writer = None

    def log_voltage(self, voltage_mv, card_volts, gain, status):
        self.write_row("set", f"{voltage_mv:.3f}", f"{card_volts:.4f}", f"{gain:g}", status)

    def note(self, text):
        self.write_row("note", note=text)

    def close(self):
        with self.lock:
            if self.file is not None:
                try:
                    self.file.close()
                except OSError:
                    pass
            self.file = None
            self.writer = None
