"""
main_window.py

The manual control window: slider, number box, nudge buttons, step size,
gain setting, the -70 mV button, the red abort button, and a live graph of
the voltage being sent. Everything goes through DAQController, this file
never touches the hardware itself.
"""

import sys
import time
from collections import deque
from PyQt6.QtWidgets import (
    QApplication, QWidget, QFrame, QVBoxLayout, QHBoxLayout, QSlider,
    QSpinBox, QPushButton, QLabel, QButtonGroup, QMessageBox, QListWidget
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QShortcut, QKeySequence

from mock_hardware import DAQController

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
SAMPLE_MS = 50         # how often the graph adds a point
LOG_MAX = 200          # how many recent changes the list keeps
LOG_DELAY_MS = 400     # wait this long after the last change before listing it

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

QSpinBox { background-color: @input_bg; border: 1px solid @input_line; border-radius: 6px;
           padding: 6px 10px; font-size: 16px; min-width: 90px; }
QSpinBox:focus { border: 1px solid @accent; }
QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }

QPushButton { background-color: @button; border: 1px solid @input_line;
              border-radius: 6px; padding: 6px 14px; }
QPushButton:hover { background-color: @button_hover; }
QPushButton:pressed { background-color: @button_pressed; }

QPushButton#theme { background-color: transparent; color: @muted; font-size: 13px;
                    padding: 4px 12px; }
QPushButton#theme:hover { background-color: @button; }

QPushButton#nudge { padding: 10px; font-size: 16px; }

QPushButton#segment { padding: 8px 12px; }
QPushButton#mini { padding: 3px 10px; font-size: 12px; }
QPushButton#segment:checked, QPushButton#mini:checked {
    background-color: @select_fill; border: 1px solid @select_fill;
    color: @select_text; font-weight: bold; }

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


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.daq = DAQController()
        self.setWindowTitle("Grosman Lab: Voltage Clamp Controller")
        self.resize(1120, 720)
        self.setMinimumSize(900, 640)
        self.dark_mode = True   # start in dark mode

        # What the graph has drawn so far (times and voltages)
        self.times = deque()
        self.values = deque()
        self.graph_seconds = GRAPH_DEFAULT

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

        # No focus on buttons so the spacebar never "clicks" one by accident
        for button in (*nudge_buttons, self.abort_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)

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
        log_layout.addWidget(make_heading("Recent Changes"))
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

        # Right side: the live graph (the theme button sits in its corner)
        graph_card = self.build_graph_card()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 22)
        layout.setSpacing(16)
        layout.addWidget(left_side, 2)
        layout.addWidget(graph_card, 3)

        # The graph gets a new point on a timer
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.record_sample)
        self.timer.start(SAMPLE_MS)

        self.update_ranges()
        self.apply_theme()
        self.log_event("Program started at 0 mV")
        self.last_logged_mv = 0

    def build_graph_card(self):
        # The box on the right with the live graph in it
        card, layout = make_card()
        title_row = QHBoxLayout()
        title_row.addWidget(make_heading("Command Voltage"))
        title_row.addStretch()

        # Buttons that pick how many seconds the graph shows
        self.window_group = QButtonGroup(self)
        if pg is not None:
            window_row = self.make_segmented(self.window_group, GRAPH_OPTIONS, "s", "mini", 52)
            title_row.addLayout(window_row)
            title_row.addSpacing(12)
            self.window_group.button(self.graph_seconds).setChecked(True)
            self.window_group.idClicked.connect(self.set_graph_window)
        title_row.addWidget(self.theme_button)
        layout.addLayout(title_row)

        self.graph_note = make_muted("")
        layout.addWidget(self.graph_note)

        self.plot = None
        if pg is None:
            self.graph_note.setText("The live graph needs pyqtgraph. "
                                    "In the terminal, run: pip install pyqtgraph")
            layout.addStretch()
            return card

        self.plot = pg.PlotWidget()
        # Turn off mouse zoom/drag so nobody messes it up by accident
        self.plot.setMouseEnabled(False, False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.plot.showGrid(x=False, y=True, alpha=0.15)
        for name in ("left", "bottom"):
            self.plot.getAxis(name).enableAutoSIPrefix(False)

        # Lines at 0 mV and at the warning limits
        self.zero_line = pg.InfiniteLine(pos=0, angle=0)
        self.warn_high = pg.InfiniteLine(pos=WARN_MV, angle=0)
        self.warn_low = pg.InfiniteLine(pos=-WARN_MV, angle=0)
        for line in (self.zero_line, self.warn_high, self.warn_low):
            self.plot.addItem(line)

        self.curve = self.plot.plot([], [])
        layout.addWidget(self.plot, 1)
        self.set_graph_window(self.graph_seconds)
        return card

    def set_graph_window(self, seconds):
        # Show the last 10, 30 or 60 seconds. The history is kept for the
        # longest one, so switching to a longer window shows what's there.
        self.graph_seconds = seconds
        self.plot.setXRange(-seconds, 0, padding=0)
        self.graph_note.setText(f"What the program is sending, last {seconds} seconds")

    def style_graph(self):
        # Match the graph to the current theme
        if self.plot is None:
            return
        c = self.colors
        self.plot.setBackground(c["card"])
        axis_pen = pg.mkPen(c["muted"])
        for name in ("left", "bottom"):
            axis = self.plot.getAxis(name)
            axis.setPen(axis_pen)
            axis.setTextPen(axis_pen)
        self.plot.setLabel("left", "mV", color=c["muted"])
        self.plot.setLabel("bottom", "Time in seconds (0 = now)", color=c["muted"])
        self.curve.setPen(pg.mkPen(c["accent"], width=2))
        self.zero_line.setPen(pg.mkPen(c["input_line"], width=1))
        dashed = pg.mkPen(c["warn"], width=1, style=Qt.PenStyle.DashLine)
        self.warn_high.setPen(dashed)
        self.warn_low.setPen(dashed)

    def record_sample(self):
        # Called every few milliseconds: add the current voltage to the
        # graph and drop anything older than the window
        if self.plot is None:
            return
        now = time.monotonic()
        self.times.append(now)
        self.values.append(self.daq.current_voltage_mv)
        while self.times and now - self.times[0] > max(GRAPH_OPTIONS):
            self.times.popleft()
            self.values.popleft()
        self.curve.setData([t - now for t in self.times], list(self.values))

    def log_event(self, text):
        # Add one line to the top of the change list
        stamp = time.strftime("%H:%M:%S")
        self.log_list.insertItem(0, f"{stamp}    {text}")
        while self.log_list.count() > LOG_MAX:
            self.log_list.takeItem(self.log_list.count() - 1)

    def log_current_value(self):
        # Runs a moment after the last change. Lists the value we ended on.
        mv = int(self.daq.current_voltage_mv)
        if mv != self.last_logged_mv:
            self.log_event(f"{mv} mV")
            self.last_logged_mv = mv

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

        # Make the graph's height fit the new limits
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

    def confirm_big_voltage(self, mv):
        # Pop up a warning and return True only if they click Yes
        answer = QMessageBox.warning(
            self,
            "Large voltage",
            f"{mv:.0f} mV is outside the normal range of \u00b1{WARN_MV} mV.\n\n"
            "Are you sure you want to set it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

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
            self.show_notice(requested)

    def show_notice(self, requested):
        # A short message under the readout explaining why a number was cut off
        gain = self.daq.command_gain
        if self.daq.card_limit_mv < self.daq.hard_max_mv:
            text = (f"{gain:g} mV/V tops out at \u00b1{self.daq.card_limit_mv:.0f} mV. "
                    "Use 100 mV/V to go further.")
        else:
            text = f"The limit is \u00b1{self.daq.hard_max_mv:.0f} mV."
        self.volts_label.setText(text)
        self.volts_label.setStyleSheet(f"color: {self.colors['warn']};")
        self.notice_timer.start()

    def clear_notice(self):
        # Put the normal text back
        self.show_value(int(self.daq.current_voltage_mv))

    def nudge(self, direction):
        step = self.step_group.checkedId()
        self.set_voltage(self.spinbox.value() + direction * step)

    def change_gain(self, gain):
        # DAQController zeroes the output before switching
        self.daq.set_gain(float(gain))
        self.update_ranges()
        self.show_value(0)
        self.change_timer.stop()
        self.log_event(f"Gain set to {gain} mV/V (output zeroed)")
        self.last_logged_mv = 0

    def abort(self):
        self.daq.zero_output()
        self.show_value(0)
        self.change_timer.stop()
        self.log_event("ABORT: output set to 0 mV")
        self.last_logged_mv = 0


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())