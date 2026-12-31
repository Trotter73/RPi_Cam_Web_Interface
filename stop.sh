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

# Stops the camera and the scheduler, along with anything left running by an
# earlier version.

# In the oldest layout the service ran this script, so stopping it from here
# would wait for itself.
if [ -e /etc/systemd/system/rpicam-schedule.service ]; then
   sudo systemctl stop rpicam-web.service rpicam-schedule.service
fi

leftovers='^([^ ]*/)?(python3|php) ([^ ]*/)?(raspimjpeg|rpicam-camera|rpicam_picamera2\.py|schedule\.php)( |$)'
if pgrep -f "$leftovers" >/dev/null; then
   sudo pkill -TERM -f "$leftovers"
   for _ in $(seq 20); do
      pgrep -f "$leftovers" >/dev/null || break
      sleep 0.25
   done
   sudo pkill -KILL -f "$leftovers"
fi
exit 0
