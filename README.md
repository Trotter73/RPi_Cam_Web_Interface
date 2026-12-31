Web based interface for controlling the Raspberry Pi Camera, includes motion detection, time lapse, and image and video recording.
Current version 6.6.26
All information on the original project can be found here: http://www.raspberrypi.org/forums/viewtopic.php?f=43&t=63276

The wiki page for the original project can be found here:

http://elinux.org/RPi-Cam-Web-Interface

This includes the installation instructions at the top and full technical details.
For latest change details see:

https://github.com/redbuttegarden/RPi_Cam_Web_Interface/commits/master/
  
This version has updates for php8.4 / Trixie. May need further changes for nginx

Raspberry Pi OS Trixie compatibility
------------------------------------

This fork includes initial Raspberry Pi OS Trixie support. On Debian 13 /
Trixie the installer defaults to:

* PHP 8.4 packages.
* `camera_backend="picamera2"` in `config.txt`.
* `python3-picamera2`, `python3-pil`, and `ffmpeg` instead of the legacy
  `gpac` / `MP4Box` package.
* Two systemd services: `rpicam-web` for the camera and `rpicam-schedule` for
  the scheduler. Restart both with `sudo systemctl restart rpicam-web`.

Older Raspberry Pi OS releases continue to default to the legacy
`raspimjpeg` backend unless `camera_backend` is changed manually.

The Picamera2 backend is installed behind the existing `raspimjpeg` command
name so the web interface, FIFO commands, preview image, status file,
scheduler, and media gallery remain compatible. Core controls are supported,
including preview, still images, video recording, timelapse, common image
settings, and MP4 remuxing with `ffmpeg`. MMAL-specific controls that do not
map cleanly to Picamera2 are accepted as no-ops and logged.

Hardware testing is currently taking place on a Raspberry Pi Zero W v1.1.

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

Not supported on Trixie
-----------------------

The old camera software had features with no direct replacement, so their
controls have been removed: image and colour effects, video stabilisation, raw
layer, motion vectors, HDMI preview and the MMAL encoder settings.

Annotation text and zoom don't work yet.

Motion detection
----------------

Press "Detect motion" on the web page. It carries on after a restart until you
turn it off. Motion records a video that ends after 5 quiet seconds. Both that
and the sensitivity are under Motion detection in the settings.

The scheduler decides what motion does, using the Motion Start and Motion Stop
commands on the Schedule page, so it must be running. Change Motion Start from
`ca 1` to `im` to take a photo instead.
Moving the camera with pan/tilt also counts as motion.
