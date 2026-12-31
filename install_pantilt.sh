#!/bin/bash
# Installs the pan/tilt service for the Pimoroni Pan-Tilt HAT.
# Usage: ./install_pantilt.sh [web folder]
# The folder is normally found from config.txt, which install.sh writes.
set -e

here="$(dirname "$(readlink -f "$0")")"
rpicamdir="html"
if [ -e "$here/config.txt" ]; then
   source "$here/config.txt"
fi
web="${1:-/var/www${rpicamdir:+/$rpicamdir}}"

if [ ! -e "$web/pipan.php" ]; then
   echo "RPi Cam isn't in $web. Give its folder, for example: $0 /var/www/picam"
   exit 1
fi
if pgrep -f '[p]ipan_pipe.py' >/dev/null; then
   echo "The old pipan_pipe.py is running and would take some of the messages."
   echo "Stop it, remove it from wherever it is started, then run this again."
   exit 1
fi

sudo apt-get install -y python3-smbus
sudo raspi-config nonint do_i2c 0

sudo install -m 755 "$here/bin/rpicam_pantilt.py" /usr/local/bin/rpicam-pantilt

# Keep any settings from an earlier install.
if [ ! -e /etc/rpicam-pantilt.conf ]; then
   sudo tee /etc/rpicam-pantilt.conf >/dev/null << 'CONF'
[pantilt]
# Limits in degrees, from -90 to 90
pan_min = -90
pan_max = 90
tilt_min = -86
tilt_max = 90

# Set to yes if the arrows move the camera the wrong way
invert_pan = no
invert_tilt = no

# Degrees per second. 0 jumps straight there
speed = 120

# Release the servos after this many seconds still. 0 holds them all the time
idle_seconds = 2
CONF
fi

sudo tee /etc/systemd/system/rpicam-pantilt.service >/dev/null << UNIT
[Unit]
Description=RPi Cam pan/tilt (Pimoroni Pan-Tilt HAT)

[Service]
ExecStart=/usr/bin/python3 /usr/local/bin/rpicam-pantilt --pipe $web/FIFO_pipan
User=www-data
SupplementaryGroups=i2c
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

# The pipe must exist before the arrows can be pressed.
sudo systemctl stop rpicam-pantilt 2>/dev/null || true
if [ ! -p "$web/FIFO_pipan" ]; then
   sudo rm -f "$web/FIFO_pipan"
   sudo mkfifo "$web/FIFO_pipan"
fi
sudo chown www-data:www-data "$web/FIFO_pipan"
sudo chmod 666 "$web/FIFO_pipan"
sudo install -m 644 -o www-data -g www-data "$here/www/pipan.php" "$web/pipan.php"

# Show the arrows on the web page, starting from the centre.
if [ -e "$web/pipan_off" ]; then
   sudo mv "$web/pipan_off" "$web/pipan_on"
fi
if [ ! -e "$web/pipan_bak.txt" ]; then
   echo -n "100 100" | sudo tee "$web/pipan_bak.txt" >/dev/null
   sudo chown www-data:www-data "$web/pipan_bak.txt"
fi

sudo systemctl daemon-reload
sudo systemctl enable rpicam-pantilt
sudo systemctl restart rpicam-pantilt

echo
if [ ! -e /dev/i2c-1 ]; then
   echo "Installed. I2C has only just been turned on, so please reboot."
elif sudo /usr/bin/python3 /usr/local/bin/rpicam-pantilt --check; then
   echo "Installed. Reload the web page and try the arrows."
else
   echo "Installed, but the HAT isn't answering. Check it is seated properly."
fi
