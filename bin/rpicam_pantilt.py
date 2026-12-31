#!/usr/bin/env python3
"""Pan/tilt service for RPi_Cam_Web_Interface and the Pimoroni Pan-Tilt HAT.

The web page writes messages such as "servo 150 150 " to a pipe. This reads
them and moves the HAT's servos over I2C. It needs only python3-smbus.

Based on pipan_pipe.py from the Pimoroni forum and the register layout in
Pimoroni's pantilthat library (MIT licence).
"""

import argparse
import configparser
import logging
import os
import re
import select
import signal
import stat
import time

I2C_BUS = 1
HAT_ADDRESS = 0x15
REG_CONFIG = 0x00
REG_PAN = 0x01
REG_TILT = 0x03
CONFIG_LIGHTS = 0b1100  # What Pimoroni's library sends as well as the servo bits.
CONFIG_SERVOS = 0b0011

# Pulse lengths, in microseconds, for -90 and +90 degrees.
PULSE_MIN = 575
PULSE_MAX = 2325

# The ranges that pipan.php sends.
PAGE_PAN = (50, 250)
PAGE_TILT = (80, 220)

STEP_SECONDS = 0.02
MESSAGE = re.compile(r"servo (-?\d+) (-?\d+)\s")

DEFAULTS = {
    "pan_min": "-90",
    "pan_max": "90",
    "tilt_min": "-86",
    "tilt_max": "90",
    "invert_pan": "no",
    "invert_tilt": "no",
    "speed": "120",
    "idle_seconds": "2",
}


def angle_to_pulse(angle):
    return round(PULSE_MIN + (angle + 90) * (PULSE_MAX - PULSE_MIN) / 180)


def pulse_to_angle(pulse):
    return (pulse - PULSE_MIN) * 180 / (PULSE_MAX - PULSE_MIN) - 90


class Axis:
    """Turns a position from the web page into an angle within the limits."""

    def __init__(self, register, page_range, low, high, invert):
        if not -90 <= low < high <= 90:
            raise ValueError("Limits must be between -90 and 90, lowest first")
        self.register = register
        self.page_low, self.page_high = page_range
        self.low, self.high, self.invert = low, high, invert
        self.current = None
        self.target = None

    def aim(self, value):
        value = min(max(value, self.page_low), self.page_high)
        part = (value - self.page_low) / (self.page_high - self.page_low)
        if self.invert:
            part = 1 - part
        self.target = self.low + part * (self.high - self.low)

    def next_angle(self, step):
        """The next position on the way to the target, or None if there."""
        if self.target is None or self.target == self.current:
            return None
        if self.current is None or step <= 0:
            return self.target
        move = min(max(self.target - self.current, -step), step)
        return self.current + move


class PanTilt:
    def __init__(self, pan, tilt, speed, idle_seconds):
        self.axes = (pan, tilt)
        self.step = speed * STEP_SECONDS
        self.idle_seconds = idle_seconds
        self.bus = None
        self.powered = False
        self.last_move = 0.0

    def connect(self):
        from smbus import SMBus

        bus = SMBus(I2C_BUS)
        try:
            for axis in self.axes:
                pulse = bus.read_word_data(HAT_ADDRESS, axis.register)
                # Straight after power-on the HAT has no position to report.
                known = PULSE_MIN <= pulse <= PULSE_MAX
                axis.current = pulse_to_angle(pulse) if known else None
        except OSError:
            bus.close()
            raise
        self.bus = bus

    def power(self, on):
        self.bus.write_byte_data(HAT_ADDRESS, REG_CONFIG, CONFIG_LIGHTS | (CONFIG_SERVOS if on else 0))
        self.powered = on

    def update(self):
        """Move one step. Returns True while there is further to go."""
        moves = [(axis, axis.next_angle(self.step)) for axis in self.axes]
        moves = [(axis, angle) for axis, angle in moves if angle is not None]
        if not moves:
            return False
        if self.bus is None:
            self.connect()
            return True
        for axis, angle in moves:
            self.bus.write_word_data(HAT_ADDRESS, axis.register, angle_to_pulse(angle))
            axis.current = angle
        if not self.powered:
            self.power(True)
        self.last_move = time.monotonic()
        return any(axis.current != axis.target for axis in self.axes)

    def rest(self):
        """Stop driving the servos once they have been still for a while."""
        if self.powered and self.idle_seconds and time.monotonic() - self.last_move > self.idle_seconds:
            self.power(False)

    def disconnect(self):
        if self.bus is not None:
            try:
                self.bus.close()
            except OSError:
                pass
        self.bus = None
        self.powered = False


def open_pipe(path):
    if os.path.isfile(path):
        # Older web pages made an ordinary file if an arrow was pressed too early.
        logging.info("Replacing the ordinary file %s with a pipe", path)
        os.remove(path)
    if not os.path.exists(path):
        os.mkfifo(path)
        os.chmod(path, 0o666)
    elif not stat.S_ISFIFO(os.stat(path).st_mode):
        raise SystemExit(f"{path} is not a pipe. Remove it and try again.")
    # Opening for writing too means the pipe never reports end of file, and the
    # web page never has to wait for us between messages.
    return os.open(path, os.O_RDWR | os.O_NONBLOCK)


def read_position(pipe, text):
    """Returns the newest (pan, tilt), or None, and any incomplete message."""
    text += os.read(pipe, 4096).decode("ascii", "replace")
    matches = list(MESSAGE.finditer(text))
    if not matches:
        return None, text[-64:]
    return tuple(int(n) for n in matches[-1].groups()), text[matches[-1].end():][-64:]


def run(pipe, pantilt):
    text = ""
    moving = False
    failing = False
    while True:
        wait = 0 if moving else 0.5
        if select.select([pipe], [], [], wait)[0]:
            position, text = read_position(pipe, text)
            if position:
                for axis, value in zip(pantilt.axes, position):
                    axis.aim(value)
        try:
            moving = pantilt.update()
            pantilt.rest()
            if failing and pantilt.bus is not None:
                logging.info("Pan-Tilt HAT is responding again")
                failing = False
        except OSError as error:
            if not failing:
                logging.error("Cannot reach the Pan-Tilt HAT: %s. Will keep trying.", error)
            failing = True
            pantilt.disconnect()
            moving = False
        if moving:
            # Pace the steps even when messages are arriving quickly.
            time.sleep(STEP_SECONDS)


def load_settings(path):
    config = configparser.ConfigParser(inline_comment_prefixes=("#",))
    config["pantilt"] = DEFAULTS
    config.read(path)
    return config["pantilt"]


def build(settings):
    return PanTilt(
        Axis(REG_PAN, PAGE_PAN, settings.getfloat("pan_min"), settings.getfloat("pan_max"),
             settings.getboolean("invert_pan")),
        Axis(REG_TILT, PAGE_TILT, settings.getfloat("tilt_min"), settings.getfloat("tilt_max"),
             settings.getboolean("invert_tilt")),
        settings.getfloat("speed"),
        settings.getfloat("idle_seconds"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pipe", default="/var/www/html/FIFO_pipan")
    parser.add_argument("--config", default="/etc/rpicam-pantilt.conf")
    parser.add_argument("--check", action="store_true", help="only check that the HAT responds")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    pantilt = build(load_settings(args.config))
    if args.check:
        try:
            pantilt.connect()
        except OSError as error:
            raise SystemExit(f"No Pan-Tilt HAT found: {error}")
        print("Pan-Tilt HAT found")
        return

    def stop(_signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    pipe = open_pipe(args.pipe)
    logging.info("Listening on %s", args.pipe)
    try:
        run(pipe, pantilt)
    finally:
        if pantilt.powered:
            try:
                pantilt.power(False)
            except OSError:
                pass


if __name__ == "__main__":
    main()
