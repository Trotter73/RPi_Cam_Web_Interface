#!/usr/bin/env python3
"""Picamera2 backend compatible with the raspimjpeg FIFO/status contract."""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional


DEFAULT_CONFIG: Dict[str, str] = {
    "annotation": "%D/%M/%Y %h:%m:%s",
    "overlay": "off",
    "overlay_size": "medium",
    "overlay_position": "bottom",
    "brightness": "50",
    "contrast": "0",
    "saturation": "0",
    "sharpness": "0",
    "iso": "0",
    "shutter_speed": "0",
    "metering_mode": "average",
    "exposure_compensation": "0",
    "exposure_mode": "auto",
    "white_balance": "auto",
    "noir_tuning": "",
    "autowbgain_r": "150",
    "autowbgain_b": "150",
    "rotation": "0",
    "hflip": "false",
    "vflip": "false",
    "width": "512",
    "quality": "50",
    "divider": "1",
    "video_width": "1920",
    "video_height": "1080",
    "video_fps": "25",
    "MP4Box": "background",
    "MP4Box_fps": "25",
    "image_width": "0",
    "image_height": "0",
    "image_quality": "85",
    "tl_interval": "30",
    "video_bitrate": "17000000",
    "video_split": "0",
    "motion_detection": "false",
    "motion_sensitivity": "50",
    "motion_quiet_seconds": "5",
    "motion_pipe": "/var/www/FIFO1",
    "base_path": "/var/www",
    "preview_path": "/dev/shm/mjpeg/cam.jpg",
    "image_path": "/var/www/media/im_%i_%Y%M%D_%h%m%s.jpg",
    "lapse_path": "/var/www/media/tl_%i_%t_%Y%M%D_%h%m%s.jpg",
    "video_path": "/var/www/media/vi_%v_%Y%M%D_%h%m%s.mp4",
    "status_file": "/dev/shm/mjpeg/status_mjpeg.txt",
    "control_file": "/var/www/FIFO",
    "media_path": "/var/www/media",
    "macros_path": "/var/www/macros",
    "user_config": "/var/www/uconfig",
    "count_format": "%04d",
    "log_file": "/var/www/scheduleLog.txt",
    "log_size": "5000",
}

CONFIG_COMMANDS = {
    "br": "brightness",
    "co": "contrast",
    "sa": "saturation",
    "ec": "exposure_compensation",
    "em": "exposure_mode",
    "wb": "white_balance",
    "sh": "sharpness",
    "is": "iso",
    "ss": "shutter_speed",
    "mm": "metering_mode",
    "qu": "image_quality",
    "bi": "video_bitrate",
    "vi": "video_split",
    "tv": "tl_interval",
    "ls": "log_size",
    "ds": "motion_sensitivity",
    "dq": "motion_quiet_seconds",
}

NO_OP_COMMANDS = {
    "ab",
    "ac",
    "as",
    "at",
    "bu",
    "ce",
    "cn",
    "hp",
    "ie",
    "mf",
    "mi",
    "mn",
    "ms",
    "mt",
    "mb",
    "me",
    "mz",
    "qp",
    "ri",
    "rl",
    "st",
    "vp",
    "vs",
    "wd",
}

# Web UI names mapped to the nearest libcamera mode. The numbers are the values
# of libcamera's AwbModeEnum, AeExposureModeEnum and AeMeteringModeEnum.
# White balance "off" is handled separately, using the manual gains.
AWB_MODES = {
    "auto": 0,
    "greyworld": 0,
    "incandescent": 1,
    "horizon": 1,
    "tungsten": 2,
    "fluorescent": 3,
    "sun": 5,
    "flash": 5,
    "cloudy": 6,
    "shade": 6,
}

# Anything not listed uses the normal mode (0).
EXPOSURE_MODES = {
    "sports": 1,
    "night": 2,
    "nightpreview": 2,
    "verylong": 2,
}

METERING_MODES = {
    "average": 0,
    "backlit": 0,
    "spot": 1,
    "matrix": 2,
}

# Pictures per second in the live view. Everything the Pi does for each picture
# adds up on a Pi Zero, so the camera runs no faster than this needs.
PREVIEW_FPS = 10
PREVIEW_FPS_WHILE_RECORDING = 5

# The hardware H.264 encoder in the Pi Zero to Pi 4 stops at this size.
MAX_VIDEO_SIZE = (1920, 1080)

# Height of the overlay text as a share of the picture.
OVERLAY_SIZES = {"small": 0.03, "medium": 0.045, "large": 0.065}

# These change the overlay, without touching the camera controls.
OVERLAY_COMMANDS = {
    "ov": ("overlay", {"off", "saved", "all"}),
    "os": ("overlay_size", set(OVERLAY_SIZES)),
    "op": ("overlay_position", {"top", "bottom"}),
}

# Motion detection looks at the live view this often, using about this many
# points across.
MOTION_SECONDS = 0.2
MOTION_POINTS = 170


def parse_bool(value: str) -> bool:
    return str(value).lower() in {"1", "true", "yes", "on"}


def safe_int(value: str, default: int) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def read_config_file(config_file: Path) -> Dict[str, str]:
    config: Dict[str, str] = {}
    if not config_file.exists():
        return config
    for raw_line in config_file.read_text(errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if " " in line:
            key, value = line.split(" ", 1)
            config[key] = value
        else:
            config[line] = ""
    return config


def load_config(paths: Iterable[Path]) -> Dict[str, str]:
    config = dict(DEFAULT_CONFIG)
    for path in paths:
        config.update(read_config_file(path))
    return config


def write_user_config(config: Dict[str, str], path: Path) -> None:
    keys = sorted(k for k in config if k in DEFAULT_CONFIG and config[k] != DEFAULT_CONFIG[k])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        fh.write("#User config file\n")
        for key in keys:
            fh.write(f"{key} {config[key]}\n")


def apply_date_tokens(pattern: str, now: Optional[datetime] = None) -> str:
    now = now or datetime.now()
    replacements = {
        "%Y": now.strftime("%Y"),
        "%M": now.strftime("%m"),
        "%D": now.strftime("%d"),
        "%h": now.strftime("%H"),
        "%m": now.strftime("%M"),
        "%s": now.strftime("%S"),
    }
    for token, value in replacements.items():
        pattern = pattern.replace(token, value)
    return pattern


def next_index(media_path: Path, kind: str, count_format: str = "%04d") -> str:
    existing: List[int] = []
    for path in media_path.rglob(f"*.{kind}*.th.jpg"):
        match = re.search(rf"\.{re.escape(kind)}(\d+)\.th\.jpg$", path.name)
        if match:
            existing.append(int(match.group(1)))
    value = max(existing, default=0) + 1
    try:
        return count_format % value
    except (TypeError, ValueError):
        return f"{value:04d}"


def fit_size(width: int, height: int, limit: tuple[int, int]) -> tuple[int, int]:
    """The requested size, shrunk to fit the limit. 0 means as large as possible."""
    if width <= 0 or height <= 0:
        width, height = limit
    scale = min(1.0, limit[0] / width, limit[1] / height)
    # The camera needs even numbers.
    return max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2)


def expand_path(pattern: str, index: str, lapse_index: int = 1, now: Optional[datetime] = None) -> Path:
    value = apply_date_tokens(pattern, now)
    value = value.replace("%i", index).replace("%v", index).replace("%t", f"{lapse_index:04d}")
    return Path(value)


def thumbnail_name(data_file: Path, kind: str, index: str) -> Path:
    return data_file.with_name(f"{data_file.name}.{kind}{index}.th.jpg")


def ffmpeg_remux_command(fps: int, input_file: Path, output_file: Path, rotation: int = 0) -> List[str]:
    # The camera cannot turn video by 90 degrees, so tag the MP4 for the player
    # to rotate. ffmpeg counts anticlockwise, the web UI counts clockwise.
    rotate = ["-display_rotation", str(-rotation)] if rotation in {90, 270} else []
    return [
        "ffmpeg",
        "-y",
        *rotate,
        "-framerate",
        str(fps),
        "-i",
        str(input_file),
        "-c",
        "copy",
        str(output_file),
    ]


class MotionDetector:
    """Spots movement by comparing small grey pictures with a slowly updated one.

    Each picture is averaged into 5 x 5 point cells, which hides sensor noise.
    """

    CELL = 5
    LEARN_SECONDS = 2.0
    FRAMES_TO_START = 2

    def __init__(self) -> None:
        self.background = None
        self.scene = None
        self.ready_at = 0.0
        self.last_motion = 0.0
        self.streak = 0
        self.active = False

    @staticmethod
    def limits(sensitivity: int) -> tuple[float, float]:
        """How much a cell must change (0-255), and what share of cells must."""
        part = max(1, min(100, sensitivity)) / 100.0
        return 30.0 * (4.0 / 30.0) ** part, 0.05 * (0.002 / 0.05) ** part

    def moved(self, frame, scene: object, sensitivity: int, now: float) -> bool:
        import numpy as np

        rows, columns = (length // self.CELL for length in frame.shape)
        cells = frame[: rows * self.CELL, : columns * self.CELL]
        # Whole-number sums, one direction at a time, are the quickest on a Pi Zero.
        cells = cells.reshape(rows, self.CELL, -1).sum(axis=1, dtype=np.uint16)
        cells = cells.reshape(rows, columns, self.CELL).sum(axis=2, dtype=np.uint16)
        cells = cells.astype(np.float32) / (self.CELL * self.CELL)
        if self.background is None or scene != self.scene or cells.shape != self.background.shape:
            self.background = cells
            self.scene = scene
            self.ready_at = now + self.LEARN_SECONDS
            return False
        change = cells - self.background
        # Exposure changes and passing clouds shift the whole picture together.
        change -= np.median(change)
        level, share = self.limits(sensitivity)
        changed = float((np.abs(change) > level).mean())
        self.background += 0.1 * (cells - self.background)
        if now < self.ready_at:
            return False
        if changed > 0.7:
            # A light was switched, rather than something moving.
            self.background = cells
            return False
        return changed >= share

    def update(self, frame, scene: object, sensitivity: int, quiet_seconds: float, now: float) -> Optional[bool]:
        """Returns True when motion starts, False when it ends, otherwise None."""
        if self.moved(frame, scene, sensitivity, now):
            self.streak += 1
            self.last_motion = now
        else:
            self.streak = 0
        if not self.active and self.streak >= self.FRAMES_TO_START:
            self.active = True
            return True
        if self.active and now - self.last_motion >= quiet_seconds:
            self.active = False
            return False
        return None


def exif_orientation(rotation: int, hflip: bool, vflip: bool) -> int:
    """The EXIF number for flipping and then turning clockwise by rotation."""
    if vflip:
        # A vertical flip is a horizontal one turned by 180 degrees.
        rotation, hflip = rotation + 180, not hflip
    return {False: (1, 6, 3, 8), True: (2, 7, 4, 5)}[hflip][rotation % 360 // 90]


class PreviewFile(io.BufferedIOBase):
    """Saves each live-view JPEG from the encoder over the last one."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.tmp = path.with_name(f".{path.stem}.tmp{path.suffix}")
        self.header = b""

    def set_orientation(self, orientation: int) -> None:
        # Browsers turn the picture themselves when it carries an EXIF orientation,
        # which costs the Pi nothing.
        self.header = b""
        if orientation != 1:
            tiff = b"MM\x00\x2a\x00\x00\x00\x08\x00\x01\x01\x12\x00\x03\x00\x00\x00\x01"
            tiff += bytes([0, orientation, 0, 0]) + b"\x00\x00\x00\x00"
            exif = b"Exif\x00\x00" + tiff
            self.header = b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif

    def writable(self) -> bool:
        return True

    def write(self, frame) -> int:
        with open(self.tmp, "wb", buffering=0) as output:
            if self.header:
                output.write(b"\xff\xd8" + self.header + frame[2:])
            else:
                output.write(frame)
        os.replace(self.tmp, self.path)
        return len(frame)


class Overlay:
    """Draws a line of text, such as the date and time, straight onto camera pictures."""

    BACKGROUND = 24
    TEXT = 235

    def __init__(self, text: str, size: str, position: str) -> None:
        self.text = text
        self.scale = OVERLAY_SIZES.get(size, OVERLAY_SIZES["medium"])
        self.top = position == "top"
        self._second = 0
        self._line = ""
        self._strips: Dict[tuple[int, int], tuple] = {}

    def height(self, picture_height: int) -> int:
        """Height of the strip with its background."""
        return max(12, int(picture_height * self.scale)) * 3 // 2 // 2 * 2

    def _strip(self, width: int, height: int):
        """The text as a grey picture that fits this size, drawn again only when it changes."""
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont

        second = int(time.time())
        if second != self._second:
            self._second = second
            line = apply_date_tokens(self.text)
            if line != self._line:
                self._line = line
                self._strips.clear()
        if (width, height) not in self._strips:
            strip_height = self.height(height)
            pad = strip_height // 4
            size = strip_height * 2 // 3
            while True:
                try:
                    font = ImageFont.truetype("DejaVuSans.ttf", size)
                except OSError:
                    font = ImageFont.load_default(size)
                text_width = int(font.getlength(self._line)) + 1
                if text_width + 2 * pad <= width or size <= 8:
                    break
                # Too long for the picture, so make it smaller.
                size = max(8, min(size - 1, size * (width - 2 * pad) // text_width))
            strip_width = min(width, text_width + 2 * pad + 1) // 2 * 2
            image = Image.new("L", (strip_width, strip_height), self.BACKGROUND)
            ImageDraw.Draw(image).text((pad, strip_height // 2), self._line, fill=self.TEXT, font=font, anchor="lm")
            grey = np.asarray(image)
            # The same as whole pixels of red, green, blue and alpha, which are much
            # quicker to copy than separate colours.
            pixels = np.repeat(grey[:, :, None], 4, axis=2).view(np.uint32)[:, :, 0]
            self._strips[width, height] = grey, pixels
        return self._strips[width, height]

    @staticmethod
    def _as_seen(plane, turn: tuple[int, bool, bool]):
        """The same memory, the way round it will be seen after flipping and turning."""
        import numpy as np

        rotation, hflip, vflip = turn
        if hflip:
            plane = plane[:, ::-1]
        if vflip:
            plane = plane[::-1]
        return np.rot90(plane, -(rotation // 90)) if rotation else plane

    def _rows(self, length: int, strip_length: int) -> slice:
        return slice(0, strip_length) if self.top else slice(length - strip_length, length)

    def draw(self, array, stream: Dict[str, object], turn: tuple[int, bool, bool]) -> None:
        width, height = stream["size"]
        if stream["format"] == "YUV420":
            stride = array.shape[1]
            planes = [self._as_seen(array[:height, :width], turn)]
            # The colours follow, at half the size and two rows to each row of the array.
            colours = array.reshape(array.shape[0] * 2, stride // 2)
            half = height // 2
            for start in (2 * height, 2 * height + half):
                planes.append(self._as_seen(colours[start : start + half, : width // 2], turn))
        else:
            planes = [self._as_seen(array[:height, :width].view("uint32")[:, :, 0], turn)]
        seen_height, seen_width = planes[0].shape
        grey, pixels = self._strip(seen_width, seen_height)
        rows, columns = grey.shape
        planes[0][self._rows(seen_height, rows), :columns] = grey if len(planes) > 1 else pixels
        for plane in planes[1:]:
            plane[self._rows(seen_height // 2, rows // 2), : columns // 2] = 128

    def hide(self, frame, turn: tuple[int, bool, bool], step: int, size: tuple[int, int]) -> None:
        """Blank the overlay's rows in a motion picture, so the clock isn't motion."""
        seen_height = size[0] if turn[0] in {90, 270} else size[1]
        view = self._as_seen(frame, turn)
        rows = min(view.shape[0], self.height(seen_height) // step + 2)
        view[self._rows(view.shape[0], rows)] = 0


class CameraAdapter:
    def start(self) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def set_preview(self, path: Path, width: int, quality: int, divider: int) -> None:
        """Where and how to keep saving the live view."""
        raise NotImplementedError

    def capture_still(self, path: Path, width: int, height: int, quality: int) -> None:
        raise NotImplementedError

    def describe(self) -> Dict[str, object]:
        """The camera's name and largest photo and video sizes."""
        raise NotImplementedError

    def noir_tuning(self) -> str:
        """The tuning file for this camera without its infrared filter, or ""."""
        return ""

    def start_recording(
        self, path: Path, width: int, height: int, fps: int, playback_fps: int, bitrate: int
    ) -> None:
        raise NotImplementedError

    def stop_recording(self) -> None:
        raise NotImplementedError

    def set_controls(self, controls: Dict[str, object]) -> None:
        raise NotImplementedError

    def set_orientation(self, rotation: int, hflip: bool, vflip: bool) -> None:
        raise NotImplementedError

    def set_overlay(self, mode: str, text: str, size: str, position: str) -> None:
        """Draw text on "saved" photos and videos, on "all" pictures, or "off"."""
        raise NotImplementedError

    def motion_frame(self) -> Optional[tuple]:
        """A small grey picture and a value that changes with the scene settings."""
        raise NotImplementedError


class Picamera2Adapter(CameraAdapter):
    def __init__(self, tuning_file: str = "") -> None:
        from libcamera import Transform
        from picamera2 import MappedArray, Picamera2
        from picamera2.encoders import H264Encoder, MJPEGEncoder
        from picamera2.outputs import FileOutput

        self._transform_cls = Transform
        self._picamera2_cls = Picamera2
        self._mapped_array_cls = MappedArray
        self._h264_encoder_cls = H264Encoder
        self._mjpeg_encoder_cls = MJPEGEncoder
        self._file_output_cls = FileOutput
        self.picam2 = Picamera2(tuning=self._load_tuning(tuning_file))
        self.recording = False
        # Capturing while another thread stops the camera would wait forever.
        self._lock = threading.RLock()
        self._controls: Dict[str, object] = {}
        self._flips = (False, False)
        self._software_rotation = 0
        self._software_flips = (False, False)
        self._last_orientation = ""
        self._scene = 0
        self._started_at = 0.0
        self._preview_file: Optional[PreviewFile] = None
        self._preview_settings = (512, 50, 1)
        self._preview_stream = "main"
        self._overlay: Optional[Overlay] = None
        self._overlay_live = False
        self._overlay_failed = False
        # Streams to draw on, with how each will be turned before it is seen.
        self._overlay_targets: List[tuple] = []

    def _load_tuning(self, name: str) -> Optional[Dict[str, object]]:
        if not name:
            return None
        try:
            return self._picamera2_cls.load_tuning_file(name)
        except (OSError, RuntimeError, ValueError) as error:
            logging.warning("Using the normal camera tuning, not %s: %s", name, error)
            return None

    def noir_tuning(self) -> str:
        name = f"{self.picam2.camera_properties.get('Model', 'unknown')}_noir.json"
        try:
            self._picamera2_cls.load_tuning_file(name)
        except (OSError, RuntimeError, ValueError):
            return ""
        return name

    def set_preview(self, path: Path, width: int, quality: int, divider: int) -> None:
        settings = (max(128, min(1024, width)), max(1, min(100, quality)), max(1, divider))
        with self._lock:
            unchanged = self._preview_file is not None and settings == self._preview_settings
            if self._preview_file is None:
                path.parent.mkdir(parents=True, exist_ok=True)
                self._preview_file = PreviewFile(path)
            self._preview_settings = settings
            if not unchanged and self.picam2.started and not self.recording:
                self._configure_preview()

    def _preview_size(self, shape: tuple[int, int]) -> tuple[int, int]:
        # The JPEG encoder works in blocks of 16, and the camera in rows of 32.
        width = min(self._preview_settings[0], shape[0]) // 32 * 32
        return width, max(16, round(width * shape[1] / shape[0] / 16) * 16)

    def _start_with_preview(self, stream: str, fps: int, wanted_fps: int) -> None:
        """Start the camera, with its hardware making the live-view JPEGs."""
        _, quality, divider = self._preview_settings
        size = self.picam2.camera_config[stream]["size"]
        # The encoder takes bits per second, and counts on 30 pictures a second.
        bits_per_pixel = 0.15 + 0.9 * quality / 100.0
        bitrate = min(25000000, int(size[0] * size[1] * bits_per_pixel * 30))
        encoder = self._mjpeg_encoder_cls(bitrate=bitrate)
        encoder.frame_skip_count = max(1, round(fps / wanted_fps)) * divider
        self._preview_file.set_orientation(exif_orientation(self._software_rotation, *self._software_flips))
        self._choose_overlay_targets("preview" if stream == "main" else "video")
        self.picam2.start_encoder(encoder, self._file_output_cls(self._preview_file), name=stream)
        self.picam2.start()
        self._preview_stream = stream
        self._scene += 1
        self._started_at = time.monotonic()

    def _stop_all(self) -> None:
        if self.picam2.started:
            self.picam2.stop()
        if self.picam2.encoders:
            self.picam2.stop_encoder()

    def set_overlay(self, mode: str, text: str, size: str, position: str) -> None:
        with self._lock:
            wanted = mode in {"saved", "all"} and text.strip()
            self._overlay = Overlay(text.strip(), size, position) if wanted else None
            self._overlay_live = mode == "all"
            self._overlay_failed = False
            self._scene += 1
            if self.picam2.started:
                self._choose_overlay_targets("video" if self.recording else "preview")

    def _choose_overlay_targets(self, kind: str) -> None:
        targets = []
        photo_turn = (self._software_rotation, *self._software_flips)
        if self._overlay:
            if kind == "still":
                targets.append(("main", photo_turn))
            elif kind == "video":
                # Videos are only ever turned, by the player.
                targets.append(("main", (self._software_rotation, False, False)))
            if self._overlay_live and kind != "still":
                targets.append(("lores" if kind == "video" else "main", photo_turn))
        self._overlay_targets = targets
        # With nothing to draw, there is nothing to do for each picture.
        self.picam2.pre_callback = self._draw_overlay if targets else None

    def _draw_overlay(self, request) -> None:
        overlay = self._overlay
        if overlay is None:
            return
        try:
            for stream, turn in self._overlay_targets:
                if request.config.get(stream):
                    with self._mapped_array_cls(request, stream) as mapped:
                        overlay.draw(mapped.array, request.config[stream], turn)
        except Exception:
            # An error here would otherwise stop the camera.
            if not self._overlay_failed:
                logging.exception("Could not draw the text overlay")
            self._overlay_failed = True

    def motion_frame(self) -> Optional[tuple]:
        with self._lock:
            if not self.picam2.started or time.monotonic() - self._started_at < 0.5:
                return None
            request = self.picam2.capture_request()
            try:
                width, height = self.picam2.camera_config[self._preview_stream]["size"]
                step = max(1, width // MOTION_POINTS)
                with self._mapped_array_cls(request, self._preview_stream, write=False) as mapped:
                    # The grey part of a YUV picture comes first. Rows can have padding.
                    frame = mapped.array[:height:step, :width:step].copy()
            finally:
                request.release()
            if self._overlay and self._overlay_live:
                turn = (self._software_rotation, *self._software_flips)
                self._overlay.hide(frame, turn, step, (width, height))
            return frame, self._scene

    def describe(self) -> Dict[str, object]:
        width, height = self.picam2.sensor_resolution
        video_width, video_height = fit_size(*MAX_VIDEO_SIZE, (width, height))
        return {
            "model": self.picam2.camera_properties.get("Model", "unknown"),
            "width": width,
            "height": height,
            "video_width": video_width,
            "video_height": video_height,
            "noir": bool(self.noir_tuning()),
        }

    def _check_flips(self) -> None:
        """Find any flip the camera refused, so that it can be done in software."""
        # libcamera ignores flips a sensor cannot do, and reports what it used.
        actual = self.picam2.camera_config["transform"]
        hflip, vflip = self._flips
        self._software_flips = (hflip != bool(actual.hflip), vflip != bool(actual.vflip))
        message = (
            f"Orientation: wanted hflip={hflip} vflip={vflip}, camera gave hflip={bool(actual.hflip)} "
            f"vflip={bool(actual.vflip)}, software rotation={self._software_rotation}"
        )
        if message != self._last_orientation:
            logging.info(message)
            self._last_orientation = message

    def _transform(self) -> object:
        hflip, vflip = self._flips
        return self._transform_cls(hflip=hflip, vflip=vflip)

    def _supported_controls(self) -> Dict[str, object]:
        # Picamera2 raises an error for controls this camera does not have.
        available = self.picam2.camera_controls
        return {name: value for name, value in self._controls.items() if name in available}

    def _preview_controls(self) -> Dict[str, object]:
        controls = self._supported_controls()
        shutter = int(controls.get("ExposureTime", 0))
        interval = 1000000 // PREVIEW_FPS
        if "FrameDurationLimits" in self.picam2.camera_controls:
            controls["FrameDurationLimits"] = (interval, max(interval, shutter))
        return controls

    def _configure_preview(self) -> None:
        self._stop_all()
        # configure() clears earlier controls, so they are passed in every time.
        config = self.picam2.create_preview_configuration(
            main={"size": self._preview_size((1024, 768)), "format": "YUV420"},
            transform=self._transform(),
            controls=self._preview_controls(),
        )
        self.picam2.configure(config)
        self._check_flips()
        self._start_with_preview("main", PREVIEW_FPS, PREVIEW_FPS)

    def start(self) -> None:
        with self._lock:
            if not self.picam2.started:
                self._configure_preview()

    def stop(self) -> None:
        with self._lock:
            self.recording = False
            self._stop_all()

    def capture_still(self, path: Path, width: int, height: int, quality: int) -> None:
        """Take a photo at up to the camera's full size, pausing the preview."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            if not self.picam2.started:
                raise RuntimeError("Camera is not running")
            self.picam2.options["quality"] = quality
            try:
                if self.recording:
                    # Changing size would interrupt the video, so use a frame of it.
                    self.picam2.capture_file(str(path))
                else:
                    self._capture_full_size(path, fit_size(width, height, self.picam2.sensor_resolution))
            finally:
                self.picam2.options.pop("quality", None)
            rotation = self._software_rotation
            hflip, vflip = self._software_flips
        if rotation or hflip or vflip:
            turn_jpeg(path, rotation, hflip, vflip, quality)

    def _capture_full_size(self, path: Path, size: tuple[int, int]) -> None:
        self._stop_all()
        try:
            while True:
                try:
                    config = self.picam2.create_still_configuration(
                        main={"size": size},
                        transform=self._transform(),
                        controls=self._supported_controls(),
                    )
                    self.picam2.configure(config)
                    self._check_flips()
                    self._choose_overlay_targets("still")
                    self.picam2.start()
                    self.picam2.capture_file(str(path))
                    return
                except (OSError, MemoryError, RuntimeError) as error:
                    # Large sensors can need more memory than a small Pi has.
                    smaller = fit_size(size[0] // 2, size[1] // 2, size)
                    if smaller[0] < 640:
                        raise
                    logging.warning("No photo at %sx%s (%s), trying %sx%s", *size, error, *smaller)
                    size = smaller
                    if self.picam2.started:
                        self.picam2.stop()
        finally:
            scene = self._scene
            self._configure_preview()
            # The view is the same as before the photo, so nothing to relearn.
            self._scene = scene

    def start_recording(
        self, path: Path, width: int, height: int, fps: int, playback_fps: int, bitrate: int
    ) -> None:
        with self._lock:
            if self.recording:
                return
            limits = self.describe()
            width, height = fit_size(width, height, (limits["video_width"], limits["video_height"]))
            self._stop_all()
            config = self.picam2.create_video_configuration(
                main={"size": (width, height)},
                lores={"size": self._preview_size((width, height)), "format": "YUV420"},
                transform=self._transform(),
                controls={**self._supported_controls(), "FrameRate": fps},
            )
            self.picam2.configure(config)
            self._check_flips()
            # Players go by the rate written in the video itself, which is otherwise
            # always 30 and can't be corrected when making the MP4.
            encoder = self._h264_encoder_cls(bitrate=bitrate, framerate=playback_fps, enable_sps_framerate=True)
            output = self._file_output_cls(str(path))
            self.picam2.start_encoder(encoder, output, name="main")
            self._start_with_preview("lores", fps, PREVIEW_FPS_WHILE_RECORDING)
            self.recording = True

    def stop_recording(self) -> None:
        with self._lock:
            if self.recording:
                self.recording = False
                self._configure_preview()

    def set_controls(self, controls: Dict[str, object]) -> None:
        with self._lock:
            self._controls = dict(controls)
            self._scene += 1
            if self.picam2.started:
                self.picam2.set_controls(
                    self._supported_controls() if self.recording else self._preview_controls()
                )

    def set_orientation(self, rotation: int, hflip: bool, vflip: bool) -> None:
        with self._lock:
            # The camera can flip, and so turn by 180 degrees, but not by 90 or 270.
            half_turn = rotation == 180
            flips = (hflip != half_turn, vflip != half_turn)
            turn = rotation if rotation in {90, 270} else 0
            if flips == self._flips and turn == self._software_rotation:
                return
            self._software_rotation = turn
            self._flips = flips
            # A flip needs a camera restart. When recording, it waits for the end.
            if self.picam2.started and not self.recording:
                self._configure_preview()


class PillowPlaceholderAdapter(CameraAdapter):
    """Test/development adapter used only when explicitly requested."""

    def __init__(self) -> None:
        self.recording_path: Optional[Path] = None

    def start(self) -> None:
        pass

    def stop(self) -> None:
        self.recording_path = None

    def set_preview(self, path: Path, width: int, quality: int, divider: int) -> None:
        self.capture_still(path, width, width * 3 // 4, quality)

    def capture_still(self, path: Path, width: int, height: int, quality: int) -> None:
        from PIL import Image, ImageDraw

        width, height = fit_size(width, height, (2592, 1944))
        path.parent.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGB", (width, height), (32, 48, 64))
        draw = ImageDraw.Draw(image)
        draw.text((12, 12), datetime.now().strftime("%Y-%m-%d %H:%M:%S"), fill=(240, 240, 240))
        image.save(path, "JPEG", quality=quality)

    def describe(self) -> Dict[str, object]:
        return {"model": "placeholder", "width": 2592, "height": 1944, "video_width": 1920, "video_height": 1080}

    def start_recording(
        self, path: Path, width: int, height: int, fps: int, playback_fps: int, bitrate: int
    ) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.recording_path = path
        path.write_bytes(b"")

    def stop_recording(self) -> None:
        if self.recording_path:
            self.recording_path.write_bytes(b"\x00\x00\x00\x01")
        self.recording_path = None

    def set_controls(self, controls: Dict[str, object]) -> None:
        pass

    def set_orientation(self, rotation: int, hflip: bool, vflip: bool) -> None:
        pass

    def set_overlay(self, mode: str, text: str, size: str, position: str) -> None:
        pass

    def motion_frame(self) -> Optional[tuple]:
        return None


def turn_jpeg(path: Path, rotation: int, hflip: bool, vflip: bool, quality: int = 90) -> None:
    """Flip a JPEG, then turn it clockwise by 0, 90 or 270 degrees."""
    from PIL import Image

    with Image.open(path) as image:
        extra = {"exif": image.info["exif"]} if "exif" in image.info else {}
        result = image.convert("RGB")
    if hflip:
        result = result.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if vflip:
        result = result.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    # Pillow counts anticlockwise.
    if rotation == 90:
        result = result.transpose(Image.Transpose.ROTATE_270)
    elif rotation == 270:
        result = result.transpose(Image.Transpose.ROTATE_90)
    result.save(path, "JPEG", quality=quality, **extra)


def resize_jpeg(source: Path, destination: Path, size: tuple[int, int], quality: int = 85) -> None:
    from PIL import Image, ImageOps

    with Image.open(source) as image:
        image.thumbnail(size)
        ImageOps.exif_transpose(image).convert("RGB").save(destination, "JPEG", quality=quality)


@dataclass
class BackendState:
    config: Dict[str, str]
    camera: CameraAdapter
    base_config: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_CONFIG))
    running: bool = False
    video: bool = False
    timelapse: bool = False
    motion: bool = False
    image: bool = False
    stop_event: threading.Event = field(default_factory=threading.Event)
    lock: threading.RLock = field(default_factory=threading.RLock)
    timelapse_thread: Optional[threading.Thread] = None
    current_video_raw: Optional[Path] = None
    current_video_output: Optional[Path] = None
    current_video_index: Optional[str] = None
    detector: MotionDetector = field(default_factory=MotionDetector)

    @property
    def media_path(self) -> Path:
        return Path(self.config["media_path"])

    @property
    def status_file(self) -> Path:
        return Path(self.config["status_file"])

    @property
    def preview_file(self) -> Path:
        return Path(self.config["preview_path"])

    @property
    def control_file(self) -> Path:
        return Path(self.config["control_file"])

    @property
    def user_config_file(self) -> Path:
        return Path(self.config["user_config"])

    def status(self) -> str:
        if self.image:
            return "image"
        if not self.running:
            return "halted"
        prefix = ""
        if self.timelapse:
            prefix += "tl_"
        if self.motion:
            prefix += "md_"
        if self.video:
            return f"{prefix}video"
        return f"{prefix}ready"

    def write_status(self) -> None:
        self.status_file.parent.mkdir(parents=True, exist_ok=True)
        self.status_file.write_text(self.status())

    def start_camera(self) -> None:
        with self.lock:
            if self.running:
                return
            self.update_orientation()
            self.update_controls()
            self.motion = parse_bool(self.config.get("motion_detection", "false"))
            self.update_preview()
            self.update_overlay()
            self.camera.start()
            self.running = True
            self.write_status()
            self.write_camera_info()

    def write_camera_info(self) -> None:
        """Tell the web page which camera is fitted and how large it can go."""
        info = self.camera.describe()
        logging.info("Camera %(model)s, photos up to %(width)sx%(height)s", info)
        (self.status_file.parent / "camera.json").write_text(json.dumps(info))

    def stop_camera(self) -> None:
        with self.lock:
            if self.video:
                self.stop_video()
            if self.timelapse:
                self.stop_timelapse()
            self.camera.stop()
            self.running = False
            self.write_status()
        self.reset_motion()

    def set_motion(self, enabled: bool) -> None:
        self.config["motion_detection"] = "true" if enabled else "false"
        with self.lock:
            self.motion = enabled
            self.write_status()
        if not enabled:
            self.reset_motion()

    def reset_motion(self) -> None:
        was_active = self.detector.active
        self.detector = MotionDetector()
        if was_active and not self.stop_event.is_set():
            self.send_motion_event(False)

    def check_motion(self) -> None:
        if not (self.running and self.motion):
            return
        found = self.camera.motion_frame()
        if found is None:
            return
        frame, scene = found
        event = self.detector.update(
            frame,
            scene,
            safe_int(self.config.get("motion_sensitivity", "50"), 50),
            max(1, safe_int(self.config.get("motion_quiet_seconds", "5"), 5)),
            time.monotonic(),
        )
        if event is not None:
            self.send_motion_event(event)

    def send_motion_event(self, started: bool) -> None:
        """Tell the scheduler, which decides what to do about it."""
        logging.info("Motion started" if started else "Motion ended")
        try:
            pipe = os.open(self.config["motion_pipe"], os.O_WRONLY | os.O_NONBLOCK)
        except OSError as error:
            logging.warning("The scheduler isn't listening for motion: %s", error)
            return
        try:
            os.write(pipe, b"1" if started else b"0")
        except OSError as error:
            logging.warning("Could not tell the scheduler about motion: %s", error)
        finally:
            os.close(pipe)

    def update_orientation(self) -> None:
        self.camera.set_orientation(
            safe_int(self.config.get("rotation", "0"), 0),
            parse_bool(self.config.get("hflip", "false")),
            parse_bool(self.config.get("vflip", "false")),
        )

    def update_controls(self) -> None:
        controls: Dict[str, object] = {}
        brightness = safe_int(self.config.get("brightness", "50"), 50)
        contrast = safe_int(self.config.get("contrast", "0"), 0)
        saturation = safe_int(self.config.get("saturation", "0"), 0)
        exposure_compensation = safe_int(self.config.get("exposure_compensation", "0"), 0)
        controls["Brightness"] = (brightness - 50) / 50.0
        controls["Contrast"] = max(0.0, 1.0 + contrast / 100.0)
        controls["Saturation"] = max(0.0, 1.0 + saturation / 100.0)
        # The old camera software counted in sixths of a stop.
        controls["ExposureValue"] = exposure_compensation / 6.0

        # 0 is normal sharpening, -100 is none, 100 is strong.
        sharpness = safe_int(self.config.get("sharpness", "0"), 0)
        controls["Sharpness"] = max(0.0, 1.0 + sharpness / (100.0 if sharpness < 0 else 33.0))

        white_balance = self.config.get("white_balance", "auto").lower()
        if white_balance == "off":
            controls["AwbEnable"] = False
            controls["ColourGains"] = (
                safe_int(self.config.get("autowbgain_r", "150"), 150) / 100.0,
                safe_int(self.config.get("autowbgain_b", "150"), 150) / 100.0,
            )
        else:
            controls["AwbEnable"] = True
            controls["AwbMode"] = AWB_MODES.get(white_balance, 0)

        controls["AeExposureMode"] = EXPOSURE_MODES.get(self.config.get("exposure_mode", "auto").lower(), 0)
        controls["AeMeteringMode"] = METERING_MODES.get(self.config.get("metering_mode", "average").lower(), 0)
        # 0 means automatic for both of these.
        controls["ExposureTime"] = max(0, safe_int(self.config.get("shutter_speed", "0"), 0))
        controls["AnalogueGain"] = max(0, safe_int(self.config.get("iso", "0"), 0)) / 100.0
        self.camera.set_controls(controls)

    def update_overlay(self) -> None:
        self.camera.set_overlay(
            self.config.get("overlay", "off"),
            self.config.get("annotation", ""),
            self.config.get("overlay_size", "medium"),
            self.config.get("overlay_position", "bottom"),
        )

    def update_preview(self) -> None:
        self.camera.set_preview(
            self.preview_file,
            safe_int(self.config.get("width", "512"), 512),
            safe_int(self.config.get("quality", "50"), 50),
            safe_int(self.config.get("divider", "1"), 1),
        )

    def capture_image(self) -> Path:
        self.start_camera()
        with self.lock:
            self.image = True
            self.write_status()
        try:
            index = next_index(self.media_path, "i", self.config.get("count_format", "%04d"))
            destination = expand_path(self.config["image_path"], index)
            self.take_photo(destination)
            make_thumbnail(destination, "i", index)
            return destination
        finally:
            with self.lock:
                self.image = False
                self.write_status()

    def take_photo(self, destination: Path) -> None:
        self.camera.capture_still(
            destination,
            safe_int(self.config.get("image_width", "0"), 0),
            safe_int(self.config.get("image_height", "0"), 0),
            max(1, min(100, safe_int(self.config.get("image_quality", "85"), 85))),
        )

    def start_video(self) -> None:
        self.start_camera()
        with self.lock:
            if self.video:
                return
            index = next_index(self.media_path, "v", self.config.get("count_format", "%04d"))
            output = expand_path(self.config["video_path"], index)
            raw = output.with_suffix(".h264")
            raw.parent.mkdir(parents=True, exist_ok=True)
            self.current_video_index = index
            self.current_video_output = output
            self.current_video_raw = raw
            self.camera.start_recording(
                raw,
                safe_int(self.config.get("video_width", "1920"), 1920),
                safe_int(self.config.get("video_height", "1080"), 1080),
                safe_int(self.config.get("video_fps", "25"), 25),
                max(1, safe_int(self.config.get("MP4Box_fps", "25"), 25)),
                safe_int(self.config.get("video_bitrate", "17000000"), 17000000),
            )
            self.video = True
            self.write_status()

    def stop_video(self) -> None:
        with self.lock:
            if not self.video:
                return
            raw = self.current_video_raw
            output = self.current_video_output
            index = self.current_video_index
            self.camera.stop_recording()
            self.video = False
            self.current_video_raw = None
            self.current_video_output = None
            self.current_video_index = None
            self.write_status()
        if raw and output and index:
            self.remux_video(raw, output)
            make_thumbnail(self.preview_file, "v", index, output)

    def remux_video(self, raw: Path, output: Path) -> None:
        fps = safe_int(self.config.get("MP4Box_fps", self.config.get("video_fps", "25")), 25)
        if self.config.get("MP4Box", "background").lower() == "off":
            return
        cmd = ffmpeg_remux_command(fps, raw, output, safe_int(self.config.get("rotation", "0"), 0))
        log_file = raw.with_suffix(".h264.log")
        with log_file.open("w") as log:
            result = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode == 0 and output.exists():
            try:
                shutil.copystat(raw, output)
            except OSError:
                pass
            raw.unlink(missing_ok=True)
            log_file.unlink(missing_ok=True)
        else:
            raw.rename(raw.with_suffix(".h264.bad"))

    def start_timelapse(self) -> None:
        self.start_camera()
        with self.lock:
            if self.timelapse:
                return
            self.timelapse = True
            self.write_status()
            self.timelapse_thread = threading.Thread(target=self.timelapse_loop, daemon=True)
            self.timelapse_thread.start()

    def stop_timelapse(self) -> None:
        with self.lock:
            self.timelapse = False
            self.write_status()
        if self.timelapse_thread:
            self.timelapse_thread.join(timeout=2)
            self.timelapse_thread = None

    def timelapse_loop(self) -> None:
        batch = next_index(self.media_path, "t", self.config.get("count_format", "%04d"))
        shot = 1
        next_shot = time.monotonic()
        while self.timelapse and not self.stop_event.is_set():
            destination = expand_path(self.config["lapse_path"], batch, shot)
            try:
                self.take_photo(destination)
                if shot == 1:
                    make_thumbnail(destination, "t", batch)
                shot += 1
            except Exception:
                logging.exception("Timelapse photo failed")
            # Count from when each photo was due, so slow photos don't add up.
            interval = max(1, safe_int(self.config.get("tl_interval", "30"), 30)) / 10.0
            next_shot = max(next_shot + interval, time.monotonic())
            while self.timelapse and not self.stop_event.is_set() and time.monotonic() < next_shot:
                self.stop_event.wait(min(0.5, max(0.0, next_shot - time.monotonic())))

    def run_macro(self, name: str) -> None:
        if not name:
            return
        macro = Path(self.config["macros_path"]) / name
        if not macro.exists():
            logging.warning("Macro not found: %s", macro)
            return
        subprocess.Popen([str(macro)], cwd=str(macro.parent))

    def handle_command(self, command: str) -> None:
        command = command.strip()
        if not command:
            return
        if command == "an" or command.startswith("an "):
            # Free text, which may have quotes in it.
            logging.info("Command: %s", command)
            self.config["annotation"] = command[3:].strip()
            self.update_overlay()
            self.save_config()
            return
        parts = shlex.split(command)
        if not parts:
            return
        code, args = parts[0], parts[1:]
        logging.info("Command: %s", command)
        if code == "ru":
            if args and args[0] == "0":
                self.stop_camera()
            else:
                self.start_camera()
        elif code == "im":
            self.capture_image()
        elif code == "ca":
            if args and args[0] == "0":
                self.stop_video()
            else:
                self.start_video()
        elif code == "tl":
            if args and args[0] == "0":
                self.stop_timelapse()
            else:
                self.start_timelapse()
        elif code == "md":
            self.set_motion(bool(args and args[0] == "1"))
            self.save_config()
        elif code == "px" and len(args) >= 7:
            self.config.update(
                {
                    "video_width": args[0],
                    "video_height": args[1],
                    "video_fps": args[2],
                    "MP4Box_fps": args[3],
                    "image_width": args[4],
                    "image_height": args[5],
                    "fps_divider": args[6],
                }
            )
            self.save_config()
        elif code == "pv" and len(args) >= 3:
            self.config.update({"quality": args[0], "width": args[1], "divider": args[2]})
            self.update_preview()
            self.save_config()
        elif code == "ro" and args:
            self.config["rotation"] = args[0]
            self.update_orientation()
            self.save_config()
        elif code == "fl" and args:
            flip = safe_int(args[0], 0)
            self.config["hflip"] = "true" if flip in {1, 3} else "false"
            self.config["vflip"] = "true" if flip in {2, 3} else "false"
            self.update_orientation()
            self.save_config()
        elif code == "bo" and args:
            mode = safe_int(args[0], 2)
            self.config["MP4Box"] = {0: "off", 1: "inline", 2: "background"}.get(mode, "background")
            self.save_config()
        elif code == "ag" and len(args) >= 2:
            self.config["autowbgain_r"] = args[0]
            self.config["autowbgain_b"] = args[1]
            self.update_controls()
            self.save_config()
        elif code == "rs":
            self.user_config_file.unlink(missing_ok=True)
            # Which camera is fitted isn't a setting to be reset.
            noir_tuning = self.config.get("noir_tuning", "")
            self.config = dict(self.base_config, noir_tuning=noir_tuning)
            if noir_tuning:
                self.save_config()
            self.set_motion(parse_bool(self.config.get("motion_detection", "false")))
            self.update_orientation()
            self.update_controls()
            self.update_preview()
            self.update_overlay()
        elif code in OVERLAY_COMMANDS and args:
            key, allowed = OVERLAY_COMMANDS[code]
            if args[0] in allowed:
                self.config[key] = args[0]
                self.update_overlay()
                self.save_config()
            else:
                logging.warning("Unknown setting: %s", command)
        elif code == "ni" and args:
            self.set_noir(args[0] == "1")
        elif code == "sc":
            logging.info("Rescan command accepted")
        elif code == "sy":
            self.run_macro(args[0] if args else "")
        elif code in CONFIG_COMMANDS and args:
            self.config[CONFIG_COMMANDS[code]] = " ".join(args)
            self.update_controls()
            self.save_config()
        elif code in NO_OP_COMMANDS:
            logging.info("Unsupported Picamera2 command accepted as no-op: %s", command)
        else:
            logging.warning("Unknown command: %s", command)

    def set_noir(self, enabled: bool) -> None:
        tuning = self.camera.noir_tuning() if enabled else ""
        if enabled and not tuning:
            logging.warning("There is no tuning for this camera without an infrared filter")
        if tuning == self.config.get("noir_tuning", ""):
            return
        self.config["noir_tuning"] = tuning
        self.save_config()
        # The camera software reads its tuning only once, so start afresh.
        logging.info("Restarting to change the camera tuning")
        self.stop_camera()
        restart_program()

    def save_config(self) -> None:
        write_user_config(self.config, self.user_config_file)


def make_thumbnail(source: Path, kind: str, index: str, data_file: Optional[Path] = None) -> None:
    data_file = data_file or source
    thumb = thumbnail_name(data_file, kind, index)
    try:
        resize_jpeg(source, thumb, (160, 120), 80)
    except Exception:
        logging.exception("Failed to create thumbnail for %s", source)


def ensure_fifo(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return
    os.mkfifo(path)
    os.chmod(path, 0o666)


def motion_loop(state: BackendState) -> None:
    failed = False
    while not state.stop_event.wait(MOTION_SECONDS if not failed else 5):
        try:
            state.check_motion()
            failed = False
        except Exception:
            if not failed:
                logging.exception("Motion detection failed")
            failed = True


def fifo_loop(state: BackendState) -> None:
    ensure_fifo(state.control_file)
    while not state.stop_event.is_set():
        with state.control_file.open("r") as fifo:
            for line in fifo:
                if state.stop_event.is_set():
                    break
                try:
                    state.handle_command(line)
                except Exception:
                    logging.exception("Command failed: %s", line.strip())
                    state.status_file.write_text("Error: command failed")


def restart_program() -> None:
    os.execv(sys.executable, [sys.executable, *sys.argv])


def build_camera_adapter(use_placeholder: bool = False, tuning_file: str = "") -> CameraAdapter:
    if use_placeholder:
        return PillowPlaceholderAdapter()
    return Picamera2Adapter(tuning_file)


def configure_logging(log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(log_path),
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s %(message)s",
    )


def installed_version(web_folder: Path) -> str:
    try:
        return (web_folder / "version.txt").read_text().strip()
    except OSError:
        return "unknown"


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Picamera2 raspimjpeg compatibility backend")
    parser.add_argument("--config", default="/etc/raspimjpeg")
    parser.add_argument("--user-config", default=None)
    parser.add_argument("--placeholder-camera", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    base_config = load_config([Path(args.config)])
    # The installer puts this in the web folder, which may be /var/www/html.
    user_config = Path(args.user_config or base_config["user_config"])
    config = load_config([Path(args.config), user_config])
    configure_logging(Path(config.get("log_file", DEFAULT_CONFIG["log_file"])))
    version = installed_version(user_config.parent)
    logging.info("Camera version %s starting, pid %s, settings from %s", version, os.getpid(), user_config)
    try:
        camera = build_camera_adapter(args.placeholder_camera, config.get("noir_tuning", ""))
    except Exception:
        # systemd tries again shortly.
        logging.exception("The camera could not be opened")
        status_file = Path(config["status_file"])
        status_file.parent.mkdir(parents=True, exist_ok=True)
        status_file.write_text("Error: no camera found")
        return 1
    state = BackendState(config=config, camera=camera, base_config=base_config)

    def stop(_signum: int, _frame: object) -> None:
        # Waiting on the FIFO resumes after a signal handler returns, so leave by
        # raising. The "finally" below then stops the camera.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        state.stop_event.set()
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    try:
        state.start_camera()
        threading.Thread(target=motion_loop, args=(state,), daemon=True).start()
        fifo_loop(state)
    except Exception:
        logging.exception("Picamera2 backend failed")
        state.status_file.parent.mkdir(parents=True, exist_ok=True)
        state.status_file.write_text("Error: Picamera2 backend failed")
        return 1
    finally:
        state.stop_camera()
    return 0


if __name__ == "__main__":
    sys.exit(main())
