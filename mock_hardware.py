"""
mock_hardware.py

The only file that talks to the DAQ card. Everything else (sliders, buttons,
protocols) goes through DAQController instead of touching the hardware.

nidaqmx only works on Windows with the card connected. On a Mac, or a PC
without the card, this runs in simulation mode and just prints what it
would have sent.
"""

import random
import sys
import threading
import time

# The card can only output about +/-10 V
CARD_MAX_VOLTS = 10.0

# In simulation, the fake cell is a plain resistor of this size.
# 1 mV across 1 GOhm is 1 pA.
SIM_RESISTANCE_GOHM = 1.0

# After a failed read, wait this long before trying again
READ_RETRY_SECONDS = 2.0


class DAQController:
    def __init__(self, device_channel="Dev1/ao0", input_channel="Dev1/ai0",
                 min_mv=-500.0, max_mv=500.0):
        self.device_channel = device_channel
        self.input_channel = input_channel
        self.device_name = ""

        # Writes can come from the ramp's thread, so only one at a time
        self.lock = threading.RLock()
        self.ao_task = None

        # The limits we never go past, no matter what
        self.hard_min_mv = min_mv
        self.hard_max_mv = max_mv

        # Last voltage we really set, so the window can read it
        self.current_voltage_mv = 0.0

        self.isreal_hardware = False

        # Set when a write to the card fails, cleared by the next good one.
        # The window shows this as a red "Card error" label.
        self.last_error = None

        # Same idea for reading the current. None means the last read worked.
        self.read_error = None
        self.ai_task = None
        self.read_retry_at = 0.0

        # Axopatch current output settings. They have to match the amplifier:
        # output gain (alpha) and headstage (beta). The amplifier sends
        # alpha x beta mV for every pA of current.
        self.output_gain = 1.0
        self.beta = 1.0

        # The window sets this so every voltage we send gets saved to the
        # log file. If it's None, nothing is saved.
        self.event_logger = None

        # Turn this on during a ramp so the terminal doesn't fill up with
        # one line per step
        self.quiet = False

        # Amplifier setting: mV on the cell for every 1 V from the card.
        # This also works out the limits we can actually reach.
        self.apply_gain(20.0)

        # Only try the real driver off the Mac. If the import fails we
        # fall back to simulation.
        if sys.platform != "darwin":
            try:
                import nidaqmx
                self.nidaqmx = nidaqmx
                self.isreal_hardware = True
                self.pick_device()
                print(f"[DAQ HARDWARE] Using NI DAQ Channel: {self.device_channel}")
            except Exception:
                self.nidaqmx = None
                print("[DAQ SIMULATION] nidaqmx not found. Running in Simulation Mode.")
        else:
            self.nidaqmx = None
            print("[DAQ SIMULATION] Running on macOS. Simulation Mode.")

    def pick_device(self):
        # Use the card this PC really has, in case it isn't called Dev1
        try:
            names = [d.name for d in self.nidaqmx.system.System.local().devices]
        except Exception as e:
            self.last_error = f"Could not look for NI devices: {e}"
            print(f"[DAQ HARDWARE ERROR] {self.last_error}")
            return
        if not names:
            self.last_error = ("No NI device found. Is the card plugged in and "
                               "the NI-DAQmx driver installed?")
            print(f"[DAQ HARDWARE ERROR] {self.last_error}")
            return
        wanted = self.device_channel.split("/")[0]
        if wanted not in names:
            print(f"[DAQ HARDWARE] {wanted} not found. Found: {', '.join(names)}. "
                  f"Using {names[0]}.")
            wanted = names[0]
            self.device_channel = f"{wanted}/ao0"
            self.input_channel = f"{wanted}/ai0"
        self.device_name = wanted

    def apply_gain(self, gain):
        # The card can only reach 10 V x gain (+/-200 mV at 20 mV/V), so
        # shrink the limits if the hard limits ask for more than that
        self.command_gain = gain
        self.card_limit_mv = CARD_MAX_VOLTS * gain
        self.min_mv = max(self.hard_min_mv, -self.card_limit_mv)
        self.max_mv = min(self.hard_max_mv, self.card_limit_mv)

    def set_gain(self, gain):
        # Zero the output first so changing the gain never causes a jump
        self.zero_output()
        # The card's voltage range depends on the gain, so start a fresh connection
        self.close_output()
        self.apply_gain(gain)

    def set_voltage(self, voltage_mv: float) -> float:
        """
        Sets the holding voltage in mV and returns what the output really is.
        Every voltage change in the app has to go through here, because
        this is where the safety limits are enforced.

        If the card refuses the write, the output is left as it was and
        last_error is filled in.
        """
        # Stay inside the safe range
        clamped_mv = max(self.min_mv, min(self.max_mv, voltage_mv))

        # The amplifier multiplies by the gain, so the card sends mV / gain
        voltage_volts = clamped_mv / self.command_gain

        if self.isreal_hardware:
            try:
                with self.lock:
                    self.write_output(voltage_volts)
                self.current_voltage_mv = clamped_mv
                self.last_error = None
                status = "ok"
            except Exception as e:
                # Don't crash the program, and don't pretend it worked
                print(f"[DAQ HARDWARE ERROR] Write failed: {e}")
                self.last_error = str(e)
                status = "FAILED"
        else:
            self.current_voltage_mv = clamped_mv
            status = "simulated"
            if not self.quiet:
                print(f"[MOCK DAQ] Output set: {clamped_mv:.1f} mV -> "
                      f"DAQ Volts: {voltage_volts:.3f} V (Gain: {self.command_gain} mV/V)")

        # Save a line in the log file for every voltage we try to send
        if self.event_logger is not None:
            self.event_logger.log_voltage(clamped_mv, voltage_volts, self.command_gain, status)

        return self.current_voltage_mv

    def write_output(self, volts):
        # One connection stays open, so the card keeps holding the voltage
        # between writes (and writing stays fast)
        if self.ao_task is None:
            task = self.nidaqmx.Task()
            try:
                task.ao_channels.add_ao_voltage_chan(
                    self.device_channel,
                    min_val=self.min_mv / self.command_gain,
                    max_val=self.max_mv / self.command_gain,
                )
            except Exception:
                task.close()
                raise
            self.ao_task = task
        try:
            self.ao_task.write(volts)
        except Exception:
            # Throw the connection away, so the next write starts fresh
            self.close_output()
            raise

    def close_output(self):
        with self.lock:
            if self.ao_task is not None:
                try:
                    self.ao_task.close()
                except Exception:
                    pass
                self.ao_task = None

    def zero_output(self):
        # Used by the red abort button and when the program closes
        return self.set_voltage(0.0)

    def read_current_pa(self):
        """
        Reads the amplifier's current output and returns it in pA.
        Returns None if it can't be read right now.
        """
        if not self.isreal_hardware:
            # Fake cell: a resistor plus a little noise
            return self.current_voltage_mv / SIM_RESISTANCE_GOHM + random.gauss(0, 0.5)

        if time.monotonic() < self.read_retry_at:
            return None
        try:
            # Keep one connection open, so reading stays fast
            if self.ai_task is None:
                self.ai_task = self.nidaqmx.Task()
                self.ai_task.ai_channels.add_ai_voltage_chan(
                    self.input_channel, min_val=-10.0, max_val=10.0)
            volts = self.ai_task.read(timeout=0.5)
            self.read_error = None
            return volts * 1000.0 / (self.output_gain * self.beta)
        except Exception as e:
            self.read_error = str(e)
            self.close_input()
            self.read_retry_at = time.monotonic() + READ_RETRY_SECONDS
            return None

    def close_input(self):
        if self.ai_task is not None:
            try:
                self.ai_task.close()
            except Exception:
                pass
            self.ai_task = None

    def close(self):
        # Called when the program shuts down
        self.close_input()
        self.close_output()


if __name__ == "__main__":
    # Quick test: run "python3 mock_hardware.py"
    daq = DAQController()
    daq.set_voltage(-70.0)   # normal value
    daq.set_voltage(600.0)   # too high for 20 mV/V, gets clamped to 200
    daq.set_gain(100.0)      # switch to 100 mV/V
    daq.set_voltage(600.0)   # now it can reach the 500 mV limit
    print(f"Current: {daq.read_current_pa():.1f} pA")
    daq.zero_output()
