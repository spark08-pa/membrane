"""
main_window.py

The manual control window: slider, number box, nudge buttons, step size,
gain setting, the -70 mV button, the red abort button, a linear ramp, and
a graph of the voltage being sent. Everything goes through DAQController,
this file never touches the hardware itself.
"""

import sys
import time
from collections import deque
from pathlib import Path
from PyQt6.QtWidgets import (
    QApplication, QWidget, QFrame, QVBoxLayout, QHBoxLayout, QSlider,
    QSpinBox, QPushButton, QLabel, QButtonGroup, QMessageBox, QListWidget,
    QCheckBox, QDoubleSpinBox, QGridLayout, QStackedWidget
)
from PyQt6.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QShortcut, QKeySequence, QIcon, QDesktopServices

from mock_hardware import DAQController
from event_log import EventLogger
from protocols import (RampRunner, SegmentRunner, ramp_levels, step_levels,
                       check_ramp, pulse_segments, check_pulse)

try:
    import pyqtgraph as pg
except ImportError:
    pg = None   # the window still works, just without the graph

RESTING_MV = -70
WARN_MV = 300          # past this (either direction) we ask "are you sure?"
STEP_OPTIONS = [10, 20, 30, 50]
GAIN_OPTIONS = [20, 100]
GRAPH_OPTIONS = [10, 30, 60]   # time windows the graph can show (seconds)
GRAPH_DEFAULT = 30             # which one it starts on
GRAPH_MAX_SECONDS = 300        # the longest custom window (history kept this long)
CUSTOM_DEFAULT = 120           # what the custom box starts at
SAMPLE_MS = 50         # how often the graph adds a point
LOG_MAX = 200          # how many recent changes the list keeps
LOG_DELAY_MS = 400     # wait this long after the last change before listing it
RAMP_UPDATE_MS = 10    # the ramp updates about this often
RAMP_MAX_STEPS = 2000  # cap so very long ramps stay light

# The two color sets. To change the look, change the hex codes here.
DARK = {
    "bg": "#0B0F19", "card": "#161F30", "line": "#1E293B",
    "text": "#F1F5F9", "muted": "#94A3B8",
    "accent": "#2DD4BF", "select_fill": "#2DD4BF", "select_text": "#0B0F19",
    "button": "#1E293B", "button_hover": "#26334A", "button_pressed": "#31405C",
    "input_bg": "#0B0F19", "input_line": "#334155",
    "warn": "#F59E0B",
    "danger": "#DC2626", "danger_hover": "#EF4444", "danger_pressed": "#B91C1C",
}
LIGHT = {
    "bg": "#F8FAFC", "card": "#FFFFFF", "line": "#E2E8F0",
    "text": "#0F172A", "muted": "#475569",
    "accent": "#0D9488", "select_fill": "#0F766E", "select_text": "#FFFFFF",
    "button": "#F1F5F9", "button_hover": "#E2E8F0", "button_pressed": "#CBD5E1",
    "input_bg": "#FFFFFF", "input_line": "#CBD5E1",
    "warn": "#B45309",
    "danger": "#DC2626", "danger_hover": "#EF4444", "danger_pressed": "#B91C1C",
}

# Shapes and layout of the look. Words starting with @ get swapped for
# the colors above.
STYLE_TEMPLATE = """
QWidget { background-color: @bg; color: @text; font-size: 14px;
          font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; }
QFrame#card { background-color: @card; border: 1px solid @line; border-radius: 8px; }
#plain { background: transparent; }
QLabel { background: transparent; border: none; }
QLabel#heading { font-size: 17px; }
QLabel#muted { color: @muted; font-size: 13px; }
QLabel#live { font-weight: bold; }
QLabel#readout { font-size: 46px; }
QToolTip { background-color: @card; color: @text; border: 1px solid @input_line; }

QSlider { background: transparent; }
QSlider::groove:horizontal { height: 4px; background: @input_line; border-radius: 2px; }
QSlider::sub-page:horizontal { background: @accent; border-radius: 2px; }
QSlider::handle:horizontal { background: @text; width: 16px; height: 16px;
                             margin: -6px 0; border-radius: 8px; }

QSpinBox, QDoubleSpinBox { background-color: @input_bg; border: 1px solid @input_line;
           border-radius: 6px; padding: 6px 10px; font-size: 16px; min-width: 90px; }
QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid @accent; }
QSpinBox:disabled, QDoubleSpinBox:disabled { color: @muted; }
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 0px; border: none; }

QCheckBox { spacing: 8px; background: transparent; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid @input_line;
                       border-radius: 4px; background: @input_bg; }
QCheckBox::indicator:checked { background: @accent; border: 1px solid @accent; }

QPushButton { background-color: @button; border: 1px solid @input_line;
              border-radius: 6px; padding: 6px 14px; }
QPushButton:hover { background-color: @button_hover; }
QPushButton:pressed { background-color: @button_pressed; }
QPushButton:disabled { color: @muted; }

QPushButton#theme { background-color: transparent; color: @muted; font-size: 13px;
                    padding: 4px 12px; }
QPushButton#theme:hover { background-color: @button; }

QPushButton#nudge { padding: 10px; font-size: 16px; }

QPushButton#segment { padding: 8px 12px; }
QPushButton#mini { padding: 3px 10px; font-size: 12px; }
QPushButton#segment:checked, QPushButton#mini:checked {
    background-color: @select_fill; border: 1px solid @select_fill;
    color: @select_text; font-weight: bold; }

QPushButton#run { background-color: @select_fill; color: @select_text; border: none;
                  padding: 10px 28px; font-size: 15px; font-weight: bold; }
QPushButton#run:hover { background-color: @accent; }
QPushButton#run:disabled { background-color: @button; color: @muted; }

QListWidget { background-color: @card; border: none; font-size: 13px; }
QListWidget::item { padding: 3px 2px; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }
QScrollBar::handle:vertical { background: @input_line; border-radius: 4px; min-height: 20px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }

QPushButton#abort { background-color: @danger; color: white; border: none;
                    padding: 16px; font-size: 17px; font-weight: bold; }
QPushButton#abort:hover { background-color: @danger_hover; }
QPushButton#abort:pressed { background-color: @danger_pressed; }
"""


def build_style(colors):
    # Swap each @name for its color. Longest names first, so @button_hover
    # doesn't get caught by @button.
    style = STYLE_TEMPLATE
    for name in sorted(colors, key=len, reverse=True):
        style = style.replace("@" + name, colors[name])
    return style


def make_card():
    # A box that holds one group of controls
    card = QFrame()
    card.setObjectName("card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 14, 18, 16)
    layout.setSpacing(10)
    return card, layout


def make_muted(text):
    # Small grey text
    label = QLabel(text)
    label.setObjectName("muted")
    return label


def make_heading(text):
    # Bigger text used for the section titles
    label = QLabel(text)
    label.setObjectName("heading")
    return label


def make_field(label_text, widget):
    # A small label sitting on top of an input box
    box = QVBoxLayout()
    box.setSpacing(4)
    box.addWidget(make_muted(label_text))
    box.addWidget(widget)
    return box


def make_spinbox(value, low, high, suffix=""):
    # A number box for the ramp settings
    box = QSpinBox()
    box.setRange(low, high)
    box.setValue(value)
    if suffix:
        box.setSuffix(suffix)
    box.editingFinished.connect(box.clearFocus)
    return box


class DurationBox(QWidget):
    # A time box with a small ms / s switch next to it
    changed = pyqtSignal()

    def __init__(self, default_ms, min_ms=0, max_ms=600000):
        super().__init__()
        self.setObjectName("plain")
        self.min_ms = min_ms
        self.max_ms = max_ms
        self.in_seconds = False

        self.box = QDoubleSpinBox()
        self.box.editingFinished.connect(self.box.clearFocus)
        self.group = QButtonGroup(self)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.box)
        for number, name in enumerate(("ms", "s")):
            button = QPushButton(name)
            button.setObjectName("mini")
            button.setCheckable(True)
            button.setMinimumWidth(40)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.group.addButton(button, number)
            row.addWidget(button)
        self.group.button(0).setChecked(True)
        self.group.idClicked.connect(self.set_unit)
        self.set_unit(0, default_ms)
        self.box.valueChanged.connect(lambda _: self.changed.emit())

    def set_unit(self, number, keep_ms=None):
        # Switch between ms and s, keeping the same time
        if keep_ms is None:
            keep_ms = self.value_ms()
        self.box.blockSignals(True)
        if number == 0:
            self.box.setDecimals(0)
            self.box.setRange(self.min_ms, self.max_ms)
            self.box.setValue(keep_ms)
            self.box.setSuffix(" ms")
        else:
            self.box.setDecimals(3)
            self.box.setRange(self.min_ms / 1000.0, self.max_ms / 1000.0)
            self.box.setValue(keep_ms / 1000.0)
            self.box.setSuffix(" s")
        self.box.blockSignals(False)
        self.in_seconds = number == 1
        self.changed.emit()

    def value_ms(self):
        value = self.box.value()
        return value * 1000.0 if self.in_seconds else value


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.daq = DAQController()
        self.setWindowTitle("Grosman Lab: Voltage Clamp Controller")
        icon_file = Path(__file__).parent / "icon.png"
        if icon_file.exists():
            self.setWindowIcon(QIcon(str(icon_file)))
        self.resize(1160, 820)
        self.setMinimumSize(940, 700)
        self.dark_mode = True   # start in dark mode

        # The log file. Every voltage the DAQ sends gets written to it.
        self.logger = EventLogger()
        self.daq.event_logger = self.logger

        # What the live graph has drawn so far (times and voltages)
        self.times = deque()
        self.values = deque()
        self.graph_seconds = GRAPH_DEFAULT

        # Ramp state
        self.runner = None
        self.ramp_running = False
        self.ramp_previous_mv = 0.0
        self.mode = "ramp"          # which protocol is showing: "ramp" or "pulse"
        self.protocol_name = "Ramp"
        self.return_after = False

        # List of recent voltage changes, newest on top
        self.log_list = QListWidget()
        self.log_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.log_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.last_logged_mv = None

        # Waits a moment after the last change, so dragging the slider
        # adds one line instead of fifty
        self.change_timer = QTimer(self)
        self.change_timer.setSingleShot(True)
        self.change_timer.setInterval(LOG_DELAY_MS)
        self.change_timer.timeout.connect(self.log_current_value)

        # Clears the short "limit" message under the readout after a few seconds
        self.notice_timer = QTimer(self)
        self.notice_timer.setSingleShot(True)
        self.notice_timer.setInterval(5000)
        self.notice_timer.timeout.connect(self.clear_notice)

        # Big readout at the top
        self.readout_label = QLabel("0 mV")
        self.readout_label.setObjectName("readout")
        self.volts_label = make_muted("")
        if self.daq.isreal_hardware:
            self.mode_label = QLabel("Mode: Real Hardware")
            self.mode_label.setObjectName("live")
        else:
            self.mode_label = make_muted("Mode: Simulation")

        # Slider only covers the normal range. Typing a number or nudging
        # can go further out, but asks for confirmation first.
        self.slider = QSlider(Qt.Orientation.Horizontal)
        # No focus, so the arrow keys are free for nudging
        self.slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.spinbox = QSpinBox()
        self.spinbox.setSuffix(" mV")
        # Only send a typed number when Enter is pressed, so typing -70
        # doesn't briefly send -7 on the way
        self.spinbox.setKeyboardTracking(False)

        # Nudge buttons
        self.down_button = QPushButton("\u25c0")
        self.up_button = QPushButton("\u25b6")
        self.rest_button = QPushButton(f"Hold at {RESTING_MV} mV")
        nudge_buttons = (self.down_button, self.up_button, self.rest_button)
        for button in nudge_buttons:
            button.setObjectName("nudge")

        # Step size and gain use button groups that look like a toggle bar.
        # The gain ones are small because they live in the top corner.
        self.step_group = QButtonGroup(self)
        step_row = self.make_segmented(self.step_group, STEP_OPTIONS, "mV", "segment")
        self.step_group.button(STEP_OPTIONS[0]).setChecked(True)

        self.gain_group = QButtonGroup(self)
        gain_row = self.make_segmented(self.gain_group, GAIN_OPTIONS, "mV/V", "mini", 92)
        self.gain_group.button(GAIN_OPTIONS[0]).setChecked(True)
        for button in self.gain_group.buttons():
            button.setToolTip("Must match the gain switch on the amplifier")

        # Small button in the corner to switch dark / light
        self.theme_button = QPushButton()
        self.theme_button.setObjectName("theme")
        self.theme_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        # Big red abort button
        self.abort_button = QPushButton("Abort / Zero   (Space)")
        self.abort_button.setObjectName("abort")

        # Ramp settings
        low = int(self.daq.hard_min_mv)
        high = int(self.daq.hard_max_mv)
        self.ramp_start = make_spinbox(-100, low, high, " mV")
        self.ramp_end = make_spinbox(100, low, high, " mV")

        # Two ways to set up a ramp: by total time, or by step size
        self.ramp_duration = DurationBox(1000, 2, 600000)
        self.ramp_step = make_spinbox(10, 1, 1000, " mV")
        self.ramp_step_time = DurationBox(100, 1, 600000)
        self.ramp_by_step = False
        self.ramp_mode_group = QButtonGroup(self)
        self.ramp_mode_row = QHBoxLayout()
        self.ramp_mode_row.setSpacing(8)
        for number, name in enumerate(("Total time", "Step size")):
            button = QPushButton(name)
            button.setObjectName("mini")
            button.setCheckable(True)
            button.setMinimumWidth(90)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.ramp_mode_group.addButton(button, number)
            self.ramp_mode_row.addWidget(button)
        self.ramp_mode_group.button(0).setChecked(True)

        self.return_check = QCheckBox("Go back to the previous value when done")
        self.return_check.setChecked(False)   # off: the ramp holds its end value
        self.run_button = QPushButton("Run Ramp")
        self.run_button.setObjectName("run")
        self.ramp_status = make_muted("")

        # Rectangular pulse settings: sit at the baseline, jump to the pulse
        # level for the pulse width, then back to the baseline
        self.pulse_base = make_spinbox(RESTING_MV, low, high, " mV")
        self.pulse_level = make_spinbox(0, low, high, " mV")
        self.pulse_repeats = make_spinbox(1, 1, 1000)
        self.pulse_before = DurationBox(100, 0, 600000)
        self.pulse_width = DurationBox(200, 1, 600000)
        self.pulse_after = DurationBox(100, 0, 600000)
        self.pulse_run_button = QPushButton("Run Pulse")
        self.pulse_run_button.setObjectName("run")

        # Switch between the two protocols
        self.mode_group = QButtonGroup(self)
        self.mode_row = QHBoxLayout()
        self.mode_row.setSpacing(8)
        for number, name in enumerate(("Linear Ramp", "Rectangular Pulse")):
            button = QPushButton(name)
            button.setObjectName("mini")
            button.setCheckable(True)
            button.setMinimumWidth(120)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.mode_group.addButton(button, number)
            self.mode_row.addWidget(button)
        self.mode_group.button(0).setChecked(True)

        # No focus on buttons so the spacebar never "clicks" one by accident
        for button in (*nudge_buttons, self.abort_button, self.run_button,
                       self.pulse_run_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.return_check.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        # Everything that gets switched off while a ramp is running
        self.manual_widgets = [self.slider, self.spinbox, *nudge_buttons,
                               *self.gain_group.buttons()]
        self.ramp_widgets = [self.ramp_start, self.ramp_end, self.ramp_duration,
                             self.ramp_step, self.ramp_step_time,
                             *self.ramp_mode_group.buttons(),
                             self.return_check, self.run_button,
                             self.pulse_base, self.pulse_level, self.pulse_repeats,
                             self.pulse_before, self.pulse_width, self.pulse_after,
                             self.pulse_run_button, *self.mode_group.buttons()]

        # Hook everything up
        self.slider.valueChanged.connect(self.set_voltage)
        self.spinbox.valueChanged.connect(self.set_voltage)
        self.spinbox.editingFinished.connect(self.spinbox.clearFocus)
        self.down_button.clicked.connect(lambda: self.nudge(-1))
        self.up_button.clicked.connect(lambda: self.nudge(1))
        self.rest_button.clicked.connect(lambda: self.set_voltage(RESTING_MV))
        self.abort_button.clicked.connect(self.abort)
        self.gain_group.idClicked.connect(self.change_gain)
        self.theme_button.clicked.connect(self.toggle_theme)
        self.run_button.clicked.connect(self.start_ramp)
        self.pulse_run_button.clicked.connect(self.start_pulse)
        self.mode_group.idClicked.connect(self.set_mode)
        for box in (self.pulse_base, self.pulse_level, self.pulse_repeats):
            box.valueChanged.connect(self.check_settings)
        for box in (self.pulse_before, self.pulse_width, self.pulse_after):
            box.changed.connect(self.check_settings)
        for box in (self.ramp_start, self.ramp_end, self.ramp_step):
            box.valueChanged.connect(self.check_settings)
        for box in (self.ramp_duration, self.ramp_step_time):
            box.changed.connect(self.check_settings)
        self.ramp_mode_group.idClicked.connect(self.set_ramp_by)

        # Hotkeys
        QShortcut(QKeySequence("Space"), self).activated.connect(self.abort)
        QShortcut(QKeySequence("Left"), self).activated.connect(lambda: self.nudge(-1))
        QShortcut(QKeySequence("Right"), self).activated.connect(lambda: self.nudge(1))

        # Left side: the controls
        readout_card, readout_layout = make_card()
        top_row = QHBoxLayout()
        top_row.addWidget(make_heading("Current Output"))
        top_row.addStretch()
        top_row.addWidget(self.mode_label)
        readout_layout.addLayout(top_row)
        readout_layout.addWidget(self.readout_label)
        readout_layout.addWidget(self.volts_label)

        control_card, control_layout = make_card()
        control_layout.addWidget(make_heading("Holding Potential"))
        slider_row = QHBoxLayout()
        slider_row.setSpacing(14)
        slider_row.addWidget(self.slider, 1)
        slider_row.addWidget(self.spinbox)
        control_layout.addLayout(slider_row)
        nudge_row = QHBoxLayout()
        nudge_row.addWidget(self.down_button, 1)
        nudge_row.addWidget(self.up_button, 1)
        nudge_row.addWidget(self.rest_button, 3)
        control_layout.addLayout(nudge_row)

        step_card, step_layout = make_card()
        step_layout.addWidget(make_heading("Step Size"))
        step_layout.addLayout(step_row)

        log_card, log_layout = make_card()
        log_header = QHBoxLayout()
        log_header.addWidget(make_heading("Recent Changes"))
        log_header.addStretch()
        self.open_logs_button = QPushButton("Open Log Folder")
        self.open_logs_button.setObjectName("mini")
        self.open_logs_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.open_logs_button.clicked.connect(self.open_log_folder)
        log_header.addWidget(self.open_logs_button)
        log_layout.addLayout(log_header)
        self.log_file_label = make_muted("")
        log_layout.addWidget(self.log_file_label)
        log_layout.addWidget(self.log_list, 1)
        log_card.setMinimumHeight(140)

        # Small gain bar above everything on the left
        gain_bar = QHBoxLayout()
        gain_bar.addWidget(make_muted("Amplifier Gain"))
        gain_bar.addStretch()
        gain_bar.addLayout(gain_row)

        left_layout = QVBoxLayout()
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(14)
        left_layout.addLayout(gain_bar)
        left_layout.addWidget(readout_card)
        left_layout.addWidget(control_card)
        left_layout.addWidget(step_card)
        left_layout.addWidget(log_card, 1)
        left_layout.addWidget(self.abort_button)
        left_side = QWidget()
        left_side.setLayout(left_layout)
        left_side.setMinimumWidth(420)
        left_side.setMaximumWidth(560)

        # Right side: the graph on top, the ramp settings underneath
        graph_card = self.build_graph_card()

        ramp_card, ramp_layout = make_card()
        mode_top = QHBoxLayout()
        mode_top.addWidget(make_heading("Protocol"))
        mode_top.addStretch()
        mode_top.addLayout(self.mode_row)
        ramp_layout.addLayout(mode_top)

        # Page 1: linear ramp
        ramp_page = QWidget()
        ramp_page.setObjectName("plain")
        ramp_page_layout = QVBoxLayout(ramp_page)
        ramp_page_layout.setContentsMargins(0, 0, 0, 0)
        ramp_page_layout.setSpacing(10)
        ramp_page_layout.addLayout(self.ramp_mode_row)
        fields = QHBoxLayout()
        fields.setSpacing(14)
        fields.addLayout(make_field("Start", self.ramp_start))
        fields.addLayout(make_field("End", self.ramp_end))

        time_page = QWidget()
        time_page.setObjectName("plain")
        time_layout = QHBoxLayout(time_page)
        time_layout.setContentsMargins(0, 0, 0, 0)
        time_layout.addLayout(make_field("Duration", self.ramp_duration))
        step_page = QWidget()
        step_page.setObjectName("plain")
        step_layout = QHBoxLayout(step_page)
        step_layout.setContentsMargins(0, 0, 0, 0)
        step_layout.setSpacing(14)
        step_layout.addLayout(make_field("Step", self.ramp_step))
        step_layout.addLayout(make_field("Time per step", self.ramp_step_time))
        self.ramp_stack = QStackedWidget()
        self.ramp_stack.setObjectName("plain")
        self.ramp_stack.addWidget(time_page)
        self.ramp_stack.addWidget(step_page)
        fields.addWidget(self.ramp_stack)
        fields.addStretch()
        ramp_page_layout.addLayout(fields)

        bottom_row = QHBoxLayout()
        bottom_row.addWidget(self.return_check)
        bottom_row.addStretch()
        bottom_row.addWidget(self.run_button)
        ramp_page_layout.addLayout(bottom_row)
        ramp_page_layout.addStretch()

        # Page 2: rectangular pulse
        pulse_page = QWidget()
        pulse_page.setObjectName("plain")
        pulse_grid = QGridLayout(pulse_page)
        pulse_grid.setContentsMargins(0, 0, 0, 0)
        pulse_grid.setHorizontalSpacing(14)
        pulse_grid.setVerticalSpacing(10)
        pulse_grid.addLayout(make_field("Baseline", self.pulse_base), 0, 0)
        pulse_grid.addLayout(make_field("Pulse level", self.pulse_level), 0, 1)
        pulse_grid.addLayout(make_field("Repeats", self.pulse_repeats), 0, 2)
        pulse_grid.addWidget(self.pulse_run_button, 0, 3, Qt.AlignmentFlag.AlignBottom)
        pulse_grid.addLayout(make_field("Wait before", self.pulse_before), 1, 0)
        pulse_grid.addLayout(make_field("Pulse width", self.pulse_width), 1, 1)
        pulse_grid.addLayout(make_field("Wait after", self.pulse_after), 1, 2)
        pulse_grid.setColumnStretch(4, 1)

        self.protocol_stack = QStackedWidget()
        self.protocol_stack.setObjectName("plain")
        self.protocol_stack.addWidget(ramp_page)
        self.protocol_stack.addWidget(pulse_page)
        ramp_layout.addWidget(self.protocol_stack)
        ramp_layout.addWidget(self.ramp_status)

        right_layout = QVBoxLayout()
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(14)
        right_layout.addWidget(graph_card, 1)
        right_layout.addWidget(ramp_card)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 22)
        layout.setSpacing(16)
        layout.addWidget(left_side, 2)
        layout.addLayout(right_layout, 3)

        # The graph gets a new point on a timer
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.record_sample)
        self.timer.start(SAMPLE_MS)

        self.update_ranges()
        self.apply_theme()
        self.check_settings()

        # Tell the list (and the log file) we've started
        if self.logger.path is not None:
            self.log_file_label.setText(f"Saving to {self.logger.path.name}")
            self.log_file_label.setToolTip(str(self.logger.path))
        else:
            self.log_file_label.setText("Log file could not be created")
            self.open_logs_button.setEnabled(False)
            self.log_event(f"Could not save log: {self.logger.error}")
        self.note("Program started at 0 mV")
        self.last_logged_mv = 0

    # ---------- graphs ----------

    def make_plot(self):
        # One graph, set up the way we want. Colors get added later.
        plot = pg.PlotWidget()
        # Turn off mouse zoom/drag so nobody messes it up by accident
        plot.setMouseEnabled(False, False)
        plot.setMenuEnabled(False)
        plot.hideButtons()
        plot.showGrid(x=False, y=True, alpha=0.15)
        for name in ("left", "bottom"):
            plot.getAxis(name).enableAutoSIPrefix(False)

        # Lines at 0 mV and at the warning limits
        lines = [pg.InfiniteLine(pos=0, angle=0),
                 pg.InfiniteLine(pos=WARN_MV, angle=0),
                 pg.InfiniteLine(pos=-WARN_MV, angle=0)]
        for line in lines:
            plot.addItem(line)
        return plot, lines

    def build_graph_card(self):
        # The box on the right with the graph in it
        card, layout = make_card()
        title_row = QHBoxLayout()
        title_row.addWidget(make_heading("Command Voltage"))
        title_row.addStretch()

        self.window_group = QButtonGroup(self)
        self.plot = None

        # Buttons that pick how many seconds the graph shows
        if pg is not None:
            window_row = self.make_segmented(self.window_group, GRAPH_OPTIONS, "s", "mini", 52)
            # Custom option: id 0 means "use the number in the box"
            custom_button = QPushButton("Custom")
            custom_button.setObjectName("mini")
            custom_button.setCheckable(True)
            custom_button.setMinimumWidth(64)
            custom_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.window_group.addButton(custom_button, 0)
            window_row.addWidget(custom_button)
            self.custom_seconds = make_spinbox(CUSTOM_DEFAULT, 1, GRAPH_MAX_SECONDS, " s")
            self.custom_seconds.setKeyboardTracking(False)
            self.custom_seconds.setMinimumWidth(80)
            self.custom_seconds.setMaximumWidth(90)
            window_row.addWidget(self.custom_seconds)
            title_row.addLayout(window_row)
            title_row.addSpacing(12)
            self.window_group.button(self.graph_seconds).setChecked(True)
            self.window_group.idClicked.connect(self.pick_window)
            self.custom_seconds.valueChanged.connect(self.pick_custom_window)
        title_row.addWidget(self.theme_button)
        layout.addLayout(title_row)

        if pg is None:
            layout.addWidget(make_muted("The graph needs pyqtgraph. "
                                        "In the terminal, run: pip install pyqtgraph"))
            layout.addStretch()
            return card

        # A rolling view of what's being sent right now
        self.plot, self.live_lines = self.make_plot()
        self.curve = self.plot.plot([], [])
        layout.addWidget(self.plot, 1)

        self.set_graph_window(self.graph_seconds)
        return card

    def pick_window(self, number):
        # A window button was clicked. 0 is the custom one.
        seconds = self.custom_seconds.value() if number == 0 else number
        self.set_graph_window(seconds)

    def pick_custom_window(self, seconds):
        # The custom box changed, so switch to custom and use it
        self.window_group.button(0).setChecked(True)
        self.set_graph_window(seconds)

    def set_graph_window(self, seconds):
        # Show the last 10, 30 or 60 seconds. The history is kept for the
        # longest one, so switching to a longer window shows what's there.
        self.graph_seconds = seconds
        self.plot.setXRange(-seconds, 0, padding=0)

    def style_graph(self):
        # Match both graphs to the current theme
        if self.plot is None:
            return
        c = self.colors
        axis_pen = pg.mkPen(c["muted"])
        dashed_warn = pg.mkPen(c["warn"], width=1, style=Qt.PenStyle.DashLine)
        for plot, lines, bottom in ((self.plot, self.live_lines, "Time (s)"),):
            plot.setBackground(c["card"])
            for name in ("left", "bottom"):
                axis = plot.getAxis(name)
                axis.setPen(axis_pen)
                axis.setTextPen(axis_pen)
            plot.setLabel("left", "mV", color=c["muted"])
            plot.setLabel("bottom", bottom, color=c["muted"])
            lines[0].setPen(pg.mkPen(c["input_line"], width=1))
            lines[1].setPen(dashed_warn)
            lines[2].setPen(dashed_warn)
        self.curve.setPen(pg.mkPen(c["accent"], width=2))

    def record_sample(self):
        # Runs every few milliseconds
        # While a protocol runs, keep the readout fresh
        if self.ramp_running:
            self.show_value(int(self.daq.current_voltage_mv))

        # Add the current voltage to the live graph and drop anything
        # older than the longest window
        if self.plot is None:
            return
        now = time.monotonic()
        self.times.append(now)
        self.values.append(self.daq.current_voltage_mv)
        while self.times and now - self.times[0] > GRAPH_MAX_SECONDS:
            self.times.popleft()
            self.values.popleft()
        self.curve.setData([t - now for t in self.times], list(self.values))

    # ---------- the list of recent changes ----------

    def open_log_folder(self):
        # Opens the folder the CSV files are saved in
        if self.logger.path is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.logger.path.parent)))

    def log_event(self, text):
        # Add one line to the top of the change list
        stamp = time.strftime("%H:%M:%S")
        self.log_list.insertItem(0, f"{stamp}    {text}")
        while self.log_list.count() > LOG_MAX:
            self.log_list.takeItem(self.log_list.count() - 1)

    def note(self, text):
        # Put a line in the list on screen AND in the log file
        self.log_event(text)
        self.logger.note(text)

    def log_current_value(self):
        # Runs a moment after the last change. Lists the value we ended on.
        mv = int(self.daq.current_voltage_mv)
        if mv != self.last_logged_mv:
            self.log_event(f"{mv} mV")
            self.last_logged_mv = mv

    # ---------- look and layout ----------

    def apply_theme(self):
        # Pick the colors, restyle the whole window, and redraw the readout
        self.colors = DARK if self.dark_mode else LIGHT
        self.setStyleSheet(build_style(self.colors))
        self.theme_button.setText("Light Mode" if self.dark_mode else "Dark Mode")
        self.style_graph()
        self.show_value(int(self.daq.current_voltage_mv))

    def toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self.apply_theme()
        self.check_settings()

    def make_segmented(self, group, options, unit, style_name, min_width=0):
        # A row of buttons where exactly one is highlighted at a time
        row = QHBoxLayout()
        row.setSpacing(8)
        for value in options:
            button = QPushButton(f"{value} {unit}")
            button.setObjectName(style_name)
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            if min_width:
                button.setMinimumWidth(min_width)  # bold text needs a little room
            group.addButton(button, value)  # the id is the number itself
            row.addWidget(button)
        return row

    def update_ranges(self):
        # The slider stops at the warning limit (or the card's limit, if
        # that's lower). The number box takes anything up to the hard limit.
        slider_low = int(max(-WARN_MV, self.daq.min_mv))
        slider_high = int(min(WARN_MV, self.daq.max_mv))
        self.slider.blockSignals(True)
        self.spinbox.blockSignals(True)
        self.slider.setRange(slider_low, slider_high)
        self.spinbox.setRange(int(self.daq.hard_min_mv), int(self.daq.hard_max_mv))
        self.slider.blockSignals(False)
        self.spinbox.blockSignals(False)

        # Make the graphs' height fit the new limits
        if self.plot is not None:
            self.plot.setYRange(self.daq.min_mv - 20, self.daq.max_mv + 20, padding=0)

    def show_value(self, mv):
        # Update the slider, number box and readout without triggering anything
        for widget in (self.slider, self.spinbox):
            widget.blockSignals(True)
            widget.setValue(mv)
            widget.blockSignals(False)
        volts = mv / self.daq.command_gain
        self.readout_label.setText(f"{mv} mV")
        self.volts_label.setText(
            f"{volts:.3f} V from the card at {self.daq.command_gain:g} mV/V")
        self.volts_label.setStyleSheet("")

        # Turn the readout amber when we're past the normal range
        color = self.colors["warn"] if abs(mv) > WARN_MV else self.colors["text"]
        self.readout_label.setStyleSheet(f"color: {color};")

    # ---------- setting a voltage by hand ----------

    def ask_yes_no(self, text):
        # Pop up a warning and return True only if they click Yes
        answer = QMessageBox.warning(
            self,
            "Large voltage",
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def confirm_big_voltage(self, mv):
        return self.ask_yes_no(
            f"{mv:.0f} mV is outside the normal range of \u00b1{WARN_MV} mV.\n\n"
            "Are you sure you want to set it?")

    def limit_message(self):
        # Explains why the number was cut off or can't be used
        gain = self.daq.command_gain
        if self.daq.card_limit_mv < self.daq.hard_max_mv:
            return (f"{gain:g} mV/V tops out at \u00b1{self.daq.card_limit_mv:.0f} mV. "
                    "Use 100 mV/V to go further.")
        return f"The limit is \u00b1{self.daq.hard_max_mv:.0f} mV."

    def set_voltage(self, mv):
        # Every change from the window ends up here
        requested = mv
        mv = max(self.daq.min_mv, min(self.daq.max_mv, mv))

        # Ask first if this is past the warning limit, unless we're just
        # moving back toward zero on the same side
        current = self.daq.current_voltage_mv
        moving_back_in = mv * current > 0 and abs(mv) <= abs(current)
        if abs(mv) > WARN_MV and not moving_back_in:
            if not self.confirm_big_voltage(mv):
                # They said no, so put the boxes back to the real value
                self.show_value(int(self.daq.current_voltage_mv))
                return

        # The DAQ checks the limits again and tells us what it really set
        actual = self.daq.set_voltage(float(mv))
        self.show_value(int(actual))
        self.change_timer.start()

        # If we had to cut the number down, say why
        if requested != mv:
            self.show_notice()

    def show_notice(self):
        # A short message under the readout explaining why a number was cut off
        self.volts_label.setText(self.limit_message())
        self.volts_label.setStyleSheet(f"color: {self.colors['warn']};")
        self.notice_timer.start()

    def clear_notice(self):
        # Put the normal text back
        self.show_value(int(self.daq.current_voltage_mv))

    def nudge(self, direction):
        if self.ramp_running:
            return
        step = self.step_group.checkedId()
        self.set_voltage(self.spinbox.value() + direction * step)

    def change_gain(self, gain):
        # DAQController zeroes the output before switching
        self.daq.set_gain(float(gain))
        self.update_ranges()
        self.show_value(0)
        self.change_timer.stop()
        self.note(f"Gain set to {gain} mV/V (output zeroed)")
        self.last_logged_mv = 0
        self.check_settings()

    def abort(self):
        # Stop a running ramp first, so it can't send anything after the zero
        ramp_was_running = self.ramp_running
        if ramp_was_running and self.runner is not None:
            self.runner.request_stop()
            self.runner.wait(2000)

        self.daq.zero_output()
        self.show_value(0)
        self.change_timer.stop()
        self.note("ABORT: output set to 0 mV")
        self.last_logged_mv = 0

        if ramp_was_running:
            self.end_ramp("")

    # ---------- the linear ramp ----------

    def set_ramp_status(self, text, warn=False):
        self.ramp_status.setText(text)
        self.ramp_status.setStyleSheet(f"color: {self.colors['warn']};" if warn else "")

    def set_ramp_by(self, number):
        # Switch the ramp between "total time" and "step size"
        self.ramp_by_step = number == 1
        self.ramp_stack.setCurrentIndex(number)
        self.check_settings()

    def ramp_plan(self):
        # Returns the list of voltages and how long each one is held (ms)
        start = self.ramp_start.value()
        end = self.ramp_end.value()
        if self.ramp_by_step:
            return step_levels(start, end, self.ramp_step.value()), self.ramp_step_time.value_ms()
        duration = self.ramp_duration.value_ms()
        steps = min(RAMP_MAX_STEPS, max(2, round(duration / RAMP_UPDATE_MS)))
        return ramp_levels(start, end, steps), duration / steps

    def ramp_problem(self):
        # Returns a message if the current ramp settings can't be run
        levels, step_ms = self.ramp_plan()
        if self.ramp_by_step and len(levels) < 2:
            return "Start and end are the same."
        problem = check_ramp(len(levels), step_ms * len(levels))
        if problem:
            return problem
        for mv in (self.ramp_start.value(), self.ramp_end.value()):
            if mv < self.daq.min_mv or mv > self.daq.max_mv:
                return self.limit_message()
        return None

    def check_settings(self):
        # Show a message only if the current settings can't be run
        if self.ramp_running:
            return
        problem = self.pulse_problem() if self.mode == "pulse" else self.ramp_problem()
        self.set_ramp_status(problem or "", warn=bool(problem))

    def set_mode(self, number):
        # Switch between the ramp and pulse settings
        self.mode = "pulse" if number == 1 else "ramp"
        self.protocol_stack.setCurrentIndex(number)
        self.check_settings()

    def pulse_plan(self):
        # The pulse as a list of (mV, ms) pieces
        return pulse_segments(
            self.pulse_base.value(), self.pulse_level.value(),
            self.pulse_before.value_ms(), self.pulse_width.value_ms(),
            self.pulse_after.value_ms(), self.pulse_repeats.value())

    def pulse_problem(self):
        # Returns a message if the current pulse settings can't be run
        problem = check_pulse(self.pulse_width.value_ms(),
                              self.pulse_after.value_ms(),
                              self.pulse_repeats.value())
        if problem:
            return problem
        for mv in (self.pulse_base.value(), self.pulse_level.value()):
            if mv < self.daq.min_mv or mv > self.daq.max_mv:
                return self.limit_message()
        return None

    def set_ramp_controls(self, running):
        # While a ramp runs, only Abort works
        for widget in self.manual_widgets:
            widget.setEnabled(not running)
        for widget in self.ramp_widgets:
            widget.setEnabled(not running)

    def start_ramp(self):
        if self.ramp_running:
            return
        problem = self.ramp_problem()
        if problem:
            self.set_ramp_status(problem, warn=True)
            return

        start = self.ramp_start.value()
        end = self.ramp_end.value()
        peak = max(abs(start), abs(end))
        if peak > WARN_MV:
            if not self.ask_yes_no(
                    f"This ramp reaches {peak:.0f} mV, which is outside the normal "
                    f"range of \u00b1{WARN_MV} mV.\n\nAre you sure you want to run it?"):
                return

        levels, step_ms = self.ramp_plan()
        total_ms = step_ms * len(levels)
        self.launch("Ramp", RampRunner(self.daq, levels, step_ms), total_ms,
                    f"Ramp started: {start} to {end} mV, {len(levels)} steps, {total_ms:g} ms",
                    self.return_check.isChecked())

    def start_pulse(self):
        if self.ramp_running:
            return
        problem = self.pulse_problem()
        if problem:
            self.set_ramp_status(problem, warn=True)
            return

        base = self.pulse_base.value()
        level = self.pulse_level.value()
        peak = max(abs(base), abs(level))
        if peak > WARN_MV:
            if not self.ask_yes_no(
                    f"This pulse reaches {peak:.0f} mV, which is outside the normal "
                    f"range of \u00b1{WARN_MV} mV.\n\nAre you sure you want to run it?"):
                return

        segments = self.pulse_plan()
        total_ms = sum(ms for _, ms in segments)
        self.launch("Pulse", SegmentRunner(self.daq, segments), total_ms,
                    f"Pulse started: {base} to {level} mV, "
                    f"{self.pulse_width.value_ms():g} ms wide, "
                    f"{self.pulse_repeats.value()} time(s)",
                    False)

    def launch(self, name, runner, total_ms, note_text, return_after):
        # Shared by the ramp and the pulse: lock the controls and start
        self.ramp_previous_mv = self.daq.current_voltage_mv
        self.protocol_name = name
        self.return_after = return_after
        self.set_ramp_status("")

        self.ramp_running = True
        self.set_ramp_controls(True)
        self.change_timer.stop()
        self.daq.quiet = True
        self.note(note_text)

        self.runner = runner
        self.runner.done.connect(self.on_ramp_done)
        self.runner.start()

    def on_ramp_done(self, completed):
        # The protocol finished by itself, or something went wrong
        if not self.ramp_running:
            return   # Abort already took care of it

        error = self.runner.error if self.runner is not None else None
        if completed:
            if self.return_after:
                self.daq.set_voltage(self.ramp_previous_mv)
            self.note(f"{self.protocol_name} finished at "
                      f"{self.daq.current_voltage_mv:.0f} mV")
        else:
            self.note(f"{self.protocol_name} stopped" + (f": {error}" if error else ""))

        self.end_ramp(f"Stopped: {error}" if error else "", warn=bool(error))
        self.show_value(int(self.daq.current_voltage_mv))
        self.last_logged_mv = int(self.daq.current_voltage_mv)

    def end_ramp(self, status_text, warn=False):
        # Clean-up that happens however it ended
        self.ramp_running = False
        self.daq.quiet = False
        if self.runner is not None:
            self.runner.wait(2000)
            self.runner = None
        self.set_ramp_controls(False)
        self.set_ramp_status(status_text, warn=warn)

    # ---------- closing ----------

    def closeEvent(self, event):
        if self.ramp_running and self.runner is not None:
            self.runner.request_stop()
            self.runner.wait(2000)
        self.logger.note("Program closed")
        self.logger.close()
        event.accept()


if __name__ == "__main__":
    # On Windows, this makes the taskbar show our icon instead of Python's
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GrosmanLab.Membrane")
        except Exception:
            pass
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())