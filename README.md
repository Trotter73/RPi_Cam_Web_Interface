RPi Cam Web Interface for Raspberry Pi OS Trixie
================================================

Version 7.0.0-beta

A web page for controlling a Raspberry Pi camera: live view, photos, video,
timelapse, motion detection, a schedule, and optional pan/tilt.

This is a version of [RPi Cam Web Interface](https://github.com/silvanmelchior/RPi_Cam_Web_Interface)
by Silvan Melchior, Bob Tidey and others, built on
[redbuttegarden's Trixie version](https://github.com/redbuttegarden/RPi_Cam_Web_Interface).
It uses Picamera2 in place of the old camera software, and needs Raspberry Pi OS
Trixie (13) or later. For older systems, use the original, which is version 6.

The web page's title, the installer and the camera's log all show the version
that is installed.

Install
-------

Check that the system sees the camera:

    rpicam-hello --list-cameras

Then:

    sudo apt update
    sudo apt install -y git
    sudo apt install -y --no-install-recommends python3-picamera2
    git clone https://github.com/Trotter73/RPi_Cam_Web_Interface.git
    cd RPi_Cam_Web_Interface
    ./install.sh

The third command is optional. On a Lite system it avoids downloading desktop
software that isn't needed.

The installer asks for the web page's folder and port, whether to start at boot,
and an optional user and password. It then shows the web page's address. If the
page can be reached from the internet, set a password.

Scripts and services
--------------------

| Script | What it does |
|--------|--------------|
| `install.sh` | Installs, or changes the settings. `./install.sh q` doesn't ask |
| `install_pantilt.sh` | Adds pan/tilt for the Pimoroni Pan-Tilt HAT |
| `update.sh` | Gets the latest version and installs it |
| `start.sh`, `stop.sh` | Start and stop the camera and scheduler |
| `remove.sh` | Uninstalls, keeping photos and videos in your home folder |

The camera runs as `rpicam-web`, the scheduler as `rpicam-schedule` and pan/tilt
as `rpicam-pantilt`. To see how they are doing:

    systemctl status rpicam-web rpicam-schedule
    journalctl -u rpicam-web -n 40

The camera's own log is `scheduleLog.txt` in the web page's folder.

Pan/tilt
--------

For the Pimoroni Pan-Tilt HAT, run `./install_pantilt.sh` after installing.
It finds the web folder by itself. Settings, including reversed
directions, are in `/etc/rpicam-pantilt.conf`.

Pan/tilt is optional. Without it, the web page doesn't show the arrows.

Cameras and sizes
-----------------

There is nothing to set up for a particular camera. Any camera that
`rpicam-hello --list-cameras` shows should work, and the web page offers the
sizes that the fitted camera allows. Photos use the camera's full size unless
you choose a smaller one.

| Camera | Sensor | Largest photo | Largest video |
|--------|--------|---------------|---------------|
| Camera Module 1, and many low-cost modules | OV5647 | 2592 x 1944 | 1920 x 1080 |
| Camera Module 2 | IMX219 or IMX355 | 3280 x 2464 | 1920 x 1080 |
| Camera Module 3 | IMX708 | 4608 x 2592 | 1920 x 1080 |
| HQ Camera | IMX477 | 4056 x 3040 | 1920 x 1080 |
| AI Camera | IMX500 | 4056 x 3040 | 1920 x 1080 |
| Global Shutter Camera | IMX296 | 1456 x 1088 | 1456 x 818 for 16:9 |

* Video stops at 1920 x 1080, which is the limit of the H.264 encoder built
  into the Pi Zero to Pi 4.
* These are the limits of the camera and encoder, not sizes that have been
  tested on every Pi. A Pi Zero has 512 MB of memory, which may not be enough
  for the 12 megapixel cameras. If a photo doesn't fit, a half-size one is
  taken instead and the log says so.
* Cameras without an infrared filter, often sold as NoIR or night vision, look
  purple in daylight. Set Camera type to NoIR under Picture. Colours will still
  not be as true as with a normal camera.
* A photo pauses the live view for a moment. During a recording, photos are
  taken from the video, so they are the size of the video.

Not supported
-------------

The old camera software had features with no direct replacement, so their
controls have been removed: image and colour effects, video stabilisation, raw
layer, motion vectors, HDMI preview and the MMAL encoder settings. nginx and lighttpd are no longer
supported either.

Zoom doesn't work yet.

Text overlay
------------

Under Text overlay you can add a line of text to photos and videos, and to the
live view as well. These are replaced in the text:

| Code | Becomes | Code | Becomes |
|------|---------|------|---------|
| `%D` | Day | `%h` | Hour |
| `%M` | Month | `%m` | Minute |
| `%Y` | Year | `%s` | Second |

The text becomes part of the photo or video and can't be removed afterwards.
Motion detection ignores that part of the picture when it is on the live view.

Video and timelapse
-------------------

Recording uses the Pi's hardware H.264 encoder, and ffmpeg then only puts the
result into an MP4 file, which is quick.

To turn a timelapse into a video, open it under Photos and videos and press
"Make video". That uses the hardware encoder too, at up to 1920 x 1080 and 25
photos a second. Reading the photos is still slow on a Pi Zero, so it runs at low
priority and the video appears when it is finished.

Motion detection
----------------

Press "Detect motion" on the web page. It carries on after a restart until you
turn it off. Motion records a video that ends after 5 quiet seconds. Both that
and the sensitivity are under Motion detection in the settings.

The scheduler decides what motion does, using the Motion Start and Motion Stop
commands on the Schedule page, so it must be running. Change Motion Start from
`ca 1` to `im` to take a photo instead.
Moving the camera with pan/tilt also counts as motion.
