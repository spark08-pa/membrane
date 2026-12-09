# Membrane: Patch-Clamp Voltage Controller

GUI software for setting holding potentials and running ramps and rectangular
pulses through an NI DAQ card and an Axopatch 200B amplifier.

## Features
- **Safety:** hard limit of +/-500 mV. Anything past +/-300 mV asks for
  confirmation first. The card's own range also limits the output (+/-200 mV
  at 20 mV/V, +/-500 mV at 100 mV/V). **Abort / Zero** (`Space`) is the
  emergency cutoff.
- **Gain:** 20 or 100 mV/V. It must match the switch on the amplifier. It is
  never remembered between sessions, so it has to be picked on purpose.
- **Protocols:** linear ramp (by total time or by step size) and rectangular
  pulse (with repeats). Time boxes switch between ms and s.
- **Graph:** command voltage, with 10 / 30 / 60 s or a custom window up to 300 s.
- **Log:** every voltage sent is saved to a CSV in the `logs` folder.
- **Simulation mode:** runs without the card (macOS, or any PC without
  `nidaqmx`).

## Setup

### 1. Get the code
    git clone https://github.com/spark08-pa/membrane.git
    cd membrane

### 2. Make a virtual environment
macOS / Linux:

    python3 -m venv venv
    source venv/bin/activate

Windows:

    python -m venv venv
    venv\Scripts\activate

### 3. Install the packages
    pip install PyQt6 pyqtgraph

On the lab PC with the card, also install:

    pip install nidaqmx

The `nidaqmx` package is only the Python side. The **NI-DAQmx driver** from
National Instruments has to be installed on the PC too. Check that the card
shows up in NI MAX.

## Run
    python main_window.py

The window says "Mode: Real Hardware" plus the card's name, or "Mode: Simulation".