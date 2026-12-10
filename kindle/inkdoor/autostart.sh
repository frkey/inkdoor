#!/bin/sh
# Run at boot by the upstart job that loop.sh installs (/etc/upstart/inkdoor.conf): shows the door
# again when the display was on before the Kindle restarted. See autostart() in common.sh.
PATH="/usr/local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin:/sbin:$PATH"
export PATH
. /mnt/us/inkdoor/common.sh
autostart
