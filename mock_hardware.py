"""
mock_hardware.py

This file defines the DAQController class. This is the only place in this whole project that is 
allowed to talk to the physical DAQ card. Every part of the program (sliders, buttons, protocols, 
etc.) should go through this class instead of touching hardware directly. 

The real hardware driver ("nidaqmx") only works on Windows, with the physical NI card plugged in. 
I'm coding this whole project on a Mac, so this class will automatically detect whether nidaqmx is 
available. 

Essentially, a computer with Windows + card connected will actually run through the program on the 
hardware. On macOS, or Windows without the card connected, the program will run in a mock mode, 
simulating the hardware behavior.

In simulation mode, instead of sending a real voltage to a real card, we just print out what would 
have happened.
"""

"""
We don't import nidaqmx at the top of the file. If so, the whole program would crash immediately 
on any computer that doesn't have nidaqmx installed. We try to import it inside the class, and 
catch the error if it's not available. 
"""

import sys

class DAQController:
  def __init__(self, device_channel="Dev1/ao0", min_mv=-300.0, max_mv=300.0):
      """"
      Parameters!
      device_channel:str 
      Name of the physical output channel on the DAQ card. 
      
      max_mv && min_mv: float
      Most negative voltage (mV) we are ever allowed to ouput. This is a safety limit to protect the 
      cell/experiment. Not necessarily the hardware. 
      """
      
      self.device_channel= device_channel
      self.min_mv = min_mv
      self.max_mv = max_mv
      self.command_gain = 20.0
      # Tracks last voltage sucessfully set. 
      self.current_voltage_mv = 0.0
      # Gets set to True only if the import below succeeds. 
      self.isreal_hardware = False
      
      # "import nidaqmx" will only succeed if nidaqmx Python package is installed AND underlying 
      # NI-DAQmx driver is installed. On any other device, this import will fail with an ImportError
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
          print("[DAQ SIMULATION] Running on macOS. Mac Simulation Mode forced.")
        
  def set_voltage(self, voltage_mv:float)->float:
    """
    Attempt to set holding potential to voltage_mv mV. 
    
    Most important safety function in the whole project. Every voltage change in the entire app must pass 
    through this function, because this is where the safety parameter lives. 
    """
    
    """
    Parameters!
    voltage_mv: float
    Desired voltage to set in millivolts (mV).
    
    Returns!
    Actual voltage that was set in mV (float), after safety clamping. Can be different from voltage_mv if 
    requested value was out of bounds. 
    """
    clamped_mv= max(self.min_mv, min(self.max_mv, voltage_mv)) # Prevents exceeding min/max 
    self.current_voltage_mv= clamped_mv # Current voltage for the GUI to read
    voltage_volts= clamped_mv/self.command_gain # Converts mV to V
      
    if self.isreal_hardware:
      # Real hardware interaction using nidaqmx
        try: 
          # Don't want to leave a task open and blocking the channel
          with self.nidaqmx.Task() as task: 
            # Tell DAQ which channel to use and what voltage range expect (V). Must match channel's real 
            # capabilities
            task.ao_channels.add_ao_voltage_chan(
              self.device_channel, 
              min_val=self.min_mv/self.command_gain, 
              max_val=self.max_mv/self.command_gain, 
            )
            # Write the desired voltage to the DAQ channel
            task.write(voltage_volts)
        except Exception as e:
          # Handle any exceptions that occur during the hardware interaction. Catches it here so whole 
          # program doesn't crash
          print(f"[DAQ HARDWARE ERROR] Write failed: {e}")
    else:
      # Simulation path. Nothing physical happens here, just log what would have been sent to verify 
      # the logic is correct
        print( f"[MOCK DAQ] Output set: {clamped_mv:.1f} mV -> "
                f"DAQ Volts: {voltage_volts:.3f} V (Gain: {self.command_gain} mV/V)")
    return clamped_mv
      
  def zero_output(self):
    # Immediately sets output to 0.0 mV. Exists as its own method so that the GUI's big red Abort button 
    # has one simple function to call. 
    return self.set_voltage(0.0)

if __name__=="__main__":
  # Quick manual test, only runs if you execute this file directly. It will not run if this file is 
  # imported into another file
  daq= DAQController() 
  daq.set_voltage(-70.0) # safe voltage change
  daq.set_voltage(500.0) # out of range to prove the safety clamp works
  daq.zero_output() # emergency zero 
  

    