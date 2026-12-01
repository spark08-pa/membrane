# Membrane — Patch-Clamp Electrophysiology Controller

GUI software for controlling membrane holding potentials and running automated stimulation protocols via an NI-DAQ card and Axopatch 200B amplifier.

## Features
- **Hardware Abstraction & Safety:** Automatic safety clamping (±300 mV), configurable command gain scaling (20 mV/V and 100 mV/V), and an instant **Abort / Zero** (`Space`) emergency cutoff.
- **Cross-Platform Simulation Mode:** Automatically runs in simulated hardware mode on macOS or any PC without `nidaqmx`/NI hardware connected.
- **Live Visualization & Logging:** Real-time 30-second rolling command voltage plot, timestamped session event logs, and Light/Dark themes.
- **Stimulation Protocols:** Supports manual holding potentials, step increments, ramps, and rectangular pulses.

## Setup & Installation

### 1. Clone the repository
git clone https://github.com/spark08-pa/membrane.git
cd membrane

### 2. Create and activate a virtual environment
**macOS / Linux:**
python3 -m venv .venv
source .venv/bin/activate

**Windows (Lab PC):**
python -m venv .venv
.venv\Scripts\activate

### 3. Install dependencies
pip install PyQt6 pyqtgraph numpy

*(On the Windows lab PC with physical NI hardware, also install the DAQ driver package:)*
pip install nidaqmx

## Running the App
python main_window.py