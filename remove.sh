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

# Removes RPi Cam Web Interface. Photos and videos are moved to your home folder.

cd "$(dirname "$(readlink -f "$0")")" || exit 1
source ./scripts_common.sh

rpicamdir="html"
if [ -e config.txt ]; then
   source ./config.txt
fi
set_web_folder
[ -e "$web/cam_pic.php" ] || fail "RPi Cam isn't in $web."

read -r -p "Remove RPi Cam Web Interface from $web? (y/N) " answer
[[ "$answer" == [yY]* ]] || exit 0

./stop.sh
sudo systemctl disable --now rpicam-web.service rpicam-schedule.service rpicam-pantilt.service >/dev/null 2>&1
sudo rm -f /etc/systemd/system/rpicam-web.service /etc/systemd/system/rpicam-schedule.service /etc/systemd/system/rpicam-pantilt.service
sudo systemctl daemon-reload

if [ -d "$web/media" ] && [ -n "$(sudo ls -A "$web/media")" ]; then
   saved="$HOME/rpicam-media-$(date +%Y%m%d-%H%M%S)"
   sudo mv "$web/media" "$saved" || fail "your photos and videos could not be moved, so $web is still there."
   sudo chown -R "$(id -u):$(id -g)" "$saved"
   echo "Your photos and videos are in $saved"
fi

# Take only what the installer and the web page put there.
for name in $(cd www && ls) media FIFO FIFO1 FIFO_pipan cam.jpg status_mjpeg.txt raspimjpeg uconfig \
      schedule.json scheduleLog.txt pipan_on pipan_bak.txt; do
   if [ -e "$web/$name" ] || [ -L "$web/$name" ]; then
      sudo rm -r "${web:?}/${name:?}"
   fi
done
if [ -n "$rpicamdir" ]; then
   sudo rmdir "$web" 2>/dev/null || echo "$web has other files in it, so it is still there."
fi

sudo rm -f /usr/local/bin/rpicam-camera /usr/local/bin/rpicam-timelapse /usr/local/bin/rpicam-pantilt /etc/rpicam-pantilt.conf
sudo rm -f /etc/raspimjpeg /etc/raspimjpeg.bak /etc/sudoers.d/RPI_Cam_Web_Interface /usr/local/.htpasswd
sudo a2dissite -q rpicam >/dev/null 2>&1
sudo rm -f /etc/apache2/sites-available/rpicam.conf
sudo sed -i "0,/^Listen .*/s//Listen 80/" /etc/apache2/ports.conf
sudo a2ensite -q 000-default >/dev/null 2>&1
sudo systemctl restart apache2

echo
echo "Removed. Other programs may use the packages it needed, so they are still installed."
echo "To remove the web server as well: sudo apt purge apache2 php libapache2-mod-php"
