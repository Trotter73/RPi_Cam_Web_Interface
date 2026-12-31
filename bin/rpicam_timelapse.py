#!/usr/bin/env python3
"""Makes a video from timelapse photos, using the Pi's hardware encoder.

Reads the photos' names from standard input, one to a line. The video appears
under its own name, with its thumbnail, only once it is complete.
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

FPS = 25
# What the hardware encoder in the Pi Zero to Pi 4 can manage.
LARGEST = (1920, 1080)

ENCODERS = (
    ("hardware", ["-c:v", "h264_v4l2m2m", "-b:v", "8M"]),
    ("software", ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-threads", "1"]),
)


def log(message):
    print(datetime.now().strftime("[%Y/%m/%d %H:%M:%S]"), message, flush=True)


def video_size(width, height):
    """The largest size that fits, in the steps that the encoder needs."""
    scale = min(1.0, LARGEST[0] / width, LARGEST[1] / height)
    return max(64, round(width * scale / 64) * 64), max(16, int(height * scale) // 16 * 16)


def reduction(width, target):
    """How often a photo can be halved while reading it, which saves most of the memory."""
    halvings = 0
    while halvings < 2 and width >> (halvings + 1) >= target - 32:
        halvings += 1
    return halvings


def make_video(photos, size, video, encoder):
    width, height = video_size(*size)
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-y",
        "-f", "image2pipe", "-framerate", str(FPS),
        "-threads", "1", "-c:v", "mjpeg", "-lowres", str(reduction(size[0], width)), "-i", "pipe:0",
        "-vf", f"scale={width}:{height}:flags=fast_bilinear:out_range=tv,format=yuv420p",
        *encoder, str(video),
    ]  # fmt: skip
    with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as ffmpeg:
        try:
            for photo in photos:
                ffmpeg.stdin.write(photo.read_bytes())
            ffmpeg.stdin.close()
        except BrokenPipeError:
            # It stopped early, and says why below.
            pass
        errors = ffmpeg.stderr.read().decode(errors="replace").strip()
    return ffmpeg.returncode == 0, errors.splitlines()[-1] if errors else ""


def main():
    from PIL import Image

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("video", type=Path)
    parser.add_argument("thumbnail", type=Path, help="picture to copy for the video's thumbnail")
    parser.add_argument("video_thumbnail", type=Path)
    args = parser.parse_args()
    photos = [Path(line) for line in sys.stdin.read().splitlines() if line]
    if not photos:
        log("There are no photos to make a video from")
        return 1

    # The camera and the web page come first.
    os.nice(19)
    started = time.monotonic()
    with Image.open(photos[0]) as image:
        size = image.size
    width, height = video_size(*size)
    log(f"Making a {width} x {height} video from {len(photos)} photos")
    unfinished = args.video.with_suffix(".part.mp4")
    for name, encoder in ENCODERS:
        done, error = make_video(photos, size, unfinished, encoder)
        if done:
            unfinished.replace(args.video)
            shutil.copy(args.thumbnail, args.video_thumbnail)
            log(f"Finished {args.video.name} with the {name} encoder in {time.monotonic() - started:.0f} seconds")
            return 0
        log(f"The {name} encoder failed: {error}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
