"""
mock_hardware.py

The only file that talks to the DAQ card. Everything else (sliders, buttons,
protocols) goes through DAQController instead of touching the hardware.

nidaqmx only works on Windows with the card connected. On a Mac, or a PC
without the card, this runs in simulation mode and just prints what it
would have sent.
"""

import sys

# The card can only output about +/-10 V
CARD_MAX_VOLTS = 10.0


class DAQController:
    def __init__(self, device_channel="Dev1/ao0", min_mv=-500.0, max_mv=500.0):
        self.device_channel = device_channel

        # The limits we never go past, no matter what
        self.hard_min_mv = min_mv
        self.hard_max_mv = max_mv

        # Last voltage we set, so the window can read it
        self.current_voltage_mv = 0.0

        self.isreal_hardware = False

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
                print(f"[DAQ HARDWARE] Connected to NI DAQ Channel: {self.device_channel}")
            except Exception:
                self.nidaqmx = None
                print("[DAQ SIMULATION] nidaqmx not found. Running in Simulation Mode.")
        else:
            self.nidaqmx = None
            print("[DAQ SIMULATION] Running on macOS. Simulation Mode.")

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
        self.apply_gain(gain)

    def set_voltage(self, voltage_mv: float) -> float:
        """
        Sets the holding voltage in mV and returns what was actually set.
        Every voltage change in the app has to go through here, because
        this is where the safety limits are enforced.
        """
        # Stay inside the safe range
        clamped_mv = max(self.min_mv, min(self.max_mv, voltage_mv))
        self.current_voltage_mv = clamped_mv

        # The amplifier multiplies by the gain, so the card sends mV / gain
        voltage_volts = clamped_mv / self.command_gain

        status = "ok"
        if self.isreal_hardware:
            try:
                # "with" closes the task for us, even if something goes wrong
                with self.nidaqmx.Task() as task:
                    task.ao_channels.add_ao_voltage_chan(
                        self.device_channel,
                        min_val=self.min_mv / self.command_gain,
                        max_val=self.max_mv / self.command_gain,
                    )
                    task.write(voltage_volts)
            except Exception as e:
                # Print the error instead of crashing the whole program
                print(f"[DAQ HARDWARE ERROR] Write failed: {e}")
                status = "FAILED"
        else:
            status = "simulated"
            if not self.quiet:
                print(f"[MOCK DAQ] Output set: {clamped_mv:.1f} mV -> "
                      f"DAQ Volts: {voltage_volts:.3f} V (Gain: {self.command_gain} mV/V)")

        # Save a line in the log file for every voltage we send
        if self.event_logger is not None:
            self.event_logger.log_voltage(clamped_mv, voltage_volts, self.command_gain, status)

        return clamped_mv

    def zero_output(self):
        # Used by the red abort button
        return self.set_voltage(0.0)


if __name__ == "__main__":
    # Quick test: run "python3 mock_hardware.py"
    daq = DAQController()
    daq.set_voltage(-70.0)   # normal value
    daq.set_voltage(600.0)   # too high for 20 mV/V, gets clamped to 200
    daq.set_gain(100.0)      # switch to 100 mV/V
    daq.set_voltage(600.0)   # now it can reach the 500 mV limit
    daq.zero_output()