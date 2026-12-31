#!/bin/bash

# Copyright (c) 2015, Bob Tidey
# All rights reserved.

# Redistribution and use, with or without modification, are permitted provided
# that the following conditions are met:
#    * Redistributions of source code must retain the above copyright
#      notice, this list of conditions and the following disclaimer.
#    * Neither the name of the copyright holder nor the
#      names of its contributors may be used to endorse or promote products
#      derived from this software without specific prior written permission.

# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
# ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
# WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
# DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY
# DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
# (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
# LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND
# ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
# (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
# SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

# Installs RPi Cam Web Interface on Raspberry Pi OS Trixie or later.
# Usage: ./install.sh       asks for the settings
#        ./install.sh q     uses the settings in config.txt without asking
# Run it again at any time to update or to change the settings. Photos, videos
# and camera settings are kept.

cd "$(dirname "$(readlink -f "$0")")" || exit 1
source ./scripts_common.sh

save_config ()
{
   {
      echo "# Settings for install.sh"
      printf 'rpicamdir=%q\nautostart=%q\nwebport=%q\nuser=%q\nwebpasswd=%q\n' \
         "$rpicamdir" "$autostart" "$webport" "$user" "$webpasswd"
   } > config.txt
   # It holds the web page's password.
   chmod 600 config.txt
}

os_version=$(. /etc/os-release; echo "${VERSION_ID:-0}")
if [ "${os_version%%.*}" -lt 13 ]; then
   fail "this needs Raspberry Pi OS Trixie (13) or later, and this is $(. /etc/os-release; echo "$PRETTY_NAME")."
fi

# Defaults for a first install
rpicamdir="html"
autostart="yes"
webport="80"
user=""
webpasswd=""
webserver="apache"
if [ -e config.txt ]; then
   source ./config.txt
fi
if [ "$webserver" != "apache" ]; then
   fail "this version only supports Apache, and config.txt says $webserver. Remove $webserver, delete config.txt and run this again."
fi
set_web_folder
old_web="$web"
# Logs from earlier versions, which could include the web page's password
rm -f install.txt start.txt stop.txt update.txt remove.txt

if [ "$1" != "q" ]; then
   command -v dialog >/dev/null || sudo apt-get install -y dialog || fail "dialog could not be installed."
   answers=$(dialog --stdout --separate-widget $'\n' \
      --title "RPi Cam Web Interface" \
      --form "\nThe web page will be at http://this-pi/folder" 15 60 5 \
      "Folder:"                      1 1 "$rpicamdir" 1 32 20 0 \
      "Start at boot (yes/no):"      2 1 "$autostart" 2 32 20 0 \
      "Web port:"                    3 1 "$webport"   3 32 20 0 \
      "User (blank for no login):"   4 1 "$user"      4 32 20 0 \
      "Password:"                    5 1 "$webpasswd" 5 32 20 0) || { clear; echo "Cancelled, nothing was changed."; exit 1; }
   clear
   { read -r rpicamdir; read -r autostart; read -r webport; read -r user; read -r webpasswd; } <<< "$answers"
fi

set_web_folder
[[ "$webport" =~ ^[0-9]+$ ]] || fail "the web port must be a number."
if [ -n "$user" ] && [ -z "$webpasswd" ]; then
   fail "a user needs a password too."
fi
save_config

echo "Installing packages..."
sudo apt-get install -y apache2 php php-cli libapache2-mod-php python3-picamera2 python3-pil ffmpeg zip ||
   fail "some packages could not be installed. Try 'sudo apt update' first."

# Stop what is running, including anything from an earlier version
./stop.sh

if [ "$web" != "$old_web" ] && [ -e "$old_web/index.php" ]; then
   echo "The web page used to be in $old_web. Its photos and videos are still there:"
   echo "copy them from $old_web/media to $web/media if you want them."
fi

sudo mkdir -p "$web/media"
colours=$(cat "$web/css/extrastyle.txt" 2>/dev/null)
sudo cp -r www/* "$web/"
# Keep the chosen colours, if this version still has them
if [ -n "$colours" ] && [ -e "$web/css/$colours" ]; then
   echo -n "$colours" | sudo tee "$web/css/extrastyle.txt" >/dev/null
fi

# Files that earlier versions installed
for name in convertCmd.txt css/es_Modern.css css/es_Night.css motion.php FIFO11 index.html \
      uPresetsN-IMX219.html uPresetsN-OV5647.html uPresetsP-IMX219.html uPresetsP-OV5647.html uPresetsv2.html; do
   if [ -e "$web/$name" ]; then
      sudo rm "${web:?}/${name:?}"
   fi
done
if [ -e "$web/pipan_on" ] && [ -e "$web/pipan_off" ]; then
   sudo rm "${web:?}/pipan_off"
fi
if grep -qs "RPi Cam Web Interface Restricted Area" "$web/.htaccess"; then
   sudo rm "${web:?}/.htaccess"
fi
sudo rm -f /opt/vc/bin/raspimjpeg /usr/bin/raspimjpeg
sudo rm -f /etc/apache2/sites-available/raspicam.conf /etc/apache2/sites-enabled/raspicam.conf
# They also set up the separate motion program, which uses a lot of CPU and
# would report motion as well as the detection that is now built in.
sudo systemctl disable --now motion.service >/dev/null 2>&1

for pipe in FIFO FIFO1; do
   if [ -e "$web/$pipe" ] && [ ! -p "$web/$pipe" ]; then
      sudo rm "${web:?}/${pipe:?}"
   fi
   if [ ! -e "$web/$pipe" ]; then
      sudo mkfifo "$web/$pipe"
   fi
   sudo chmod 666 "$web/$pipe"
done

# These are kept in memory, because they change all the time.
sudo install -d -o www-data -g www-data -m 777 /dev/shm/mjpeg
if [ ! -e /dev/shm/mjpeg/status_mjpeg.txt ]; then
   echo -n "halted" | sudo tee /dev/shm/mjpeg/status_mjpeg.txt >/dev/null
fi
sudo chown www-data:www-data /dev/shm/mjpeg/status_mjpeg.txt
sudo ln -sfn /dev/shm/mjpeg/status_mjpeg.txt "$web/status_mjpeg.txt"
sudo ln -sfn /dev/shm/mjpeg/cam.jpg "$web/cam.jpg"

# Camera settings. Changes made on the web page are in uconfig.
if [ -e /etc/raspimjpeg ]; then
   sudo cp /etc/raspimjpeg /etc/raspimjpeg.bak
fi
sed "s#/var/www#$web#g" etc/camera.conf | sudo tee /etc/raspimjpeg >/dev/null
sudo ln -sfn /etc/raspimjpeg "$web/raspimjpeg"
sudo chown -R www-data:www-data "$web"

sudo install -m 440 etc/sudoers.d/RPI_Cam_Web_Interface /etc/sudoers.d/
sudo usermod -a -G video www-data

# Web server
if [ -n "$user" ]; then
   echo "$webpasswd" | sudo htpasswd -i -B -c /usr/local/.htpasswd "$user"
   sudo chown root:www-data /usr/local/.htpasswd
   sudo chmod 640 /usr/local/.htpasswd
   access='\t\tAuthType Basic\n\t\tAuthName "RPi Cam"\n\t\tAuthUserFile /usr/local/.htpasswd\n\t\tRequire valid-user'
else
   access='\t\tRequire all granted'
fi
redirect=""
if [ -n "$path" ]; then
   redirect="\\tRedirectMatch ^/\$ $path/"
fi
sed -e "s#@PORT@#$webport#" -e "s#@WEBDIR@#$web#" -e "s#@ACCESS@#$access#" -e "s#@REDIRECT@#$redirect#" etc/apache2/rpicam.conf |
   sudo tee /etc/apache2/sites-available/rpicam.conf >/dev/null
sudo sed -i "0,/^Listen .*/s//Listen $webport/" /etc/apache2/ports.conf
sudo a2dissite -q 000-default >/dev/null 2>&1
sudo a2ensite -q rpicam >/dev/null
sudo apache2ctl configtest || fail "Apache does not accept its settings."
sudo systemctl restart apache2

# Services
sudo install -m 755 bin/rpicam_picamera2.py /usr/local/bin/rpicam-camera
sudo install -m 755 bin/rpicam_timelapse.py /usr/local/bin/rpicam-timelapse
sudo cp etc/systemd/rpicam-web.service /etc/systemd/system/
sed "s#@WEBDIR@#$web#g" etc/systemd/rpicam-schedule.service | sudo tee /etc/systemd/system/rpicam-schedule.service >/dev/null
sudo systemctl daemon-reload
if [ "$autostart" == "yes" ]; then
   sudo systemctl enable rpicam-web.service
else
   sudo systemctl disable rpicam-web.service
fi
./start.sh

# Pan/tilt is optional, so only update it where it is already in use
if [ -e /etc/systemd/system/rpicam-pantilt.service ]; then
   ./install_pantilt.sh "$web"
fi

port=""
if [ "$webport" != "80" ]; then
   port=":$webport"
fi
echo
echo "Installed version $(cat www/version.txt). The camera takes a few seconds to start."
echo "Web page: http://$(hostname -I | cut -d ' ' -f 1)$port$path/"
