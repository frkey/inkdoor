#!/bin/sh
# Main loop: stops the Kindle UI and keeps the screen updated.
# To get the normal Kindle back, restart it (hold the power button).
. /mnt/us/inkdoor/common.sh
take_lock || exit 0
log "display started ($URL every ${INTERVAL}s)"

lipc-set-prop com.lab126.powerd preventScreenSaver 1
sleep 2
stop lab126_gui >/dev/null 2>&1 || /etc/init.d/framework stop >/dev/null 2>&1
sleep 3
eips -c
power_watch_start           # logs powerd's sleep events and wakes the Kindle back up
watchdog_start              # a Kindle that stops responding restarts by itself

count=0
failures=0
while true; do
  pause=$INTERVAL
  if ensure_wifi && download; then
    if [ $((count % FULL_REFRESH_EVERY)) -eq 0 ]; then
      eips -f -g "$IMG"
    else
      eips -g "$IMG"
    fi
    apply_light             # after the image: the light can never delay the door
    count=$((count + 1))
    failures=0
    pause="$(next_wait)"    # sooner when the server renders again soon (a meeting starts or ends)
  else
    failures=$((failures + 1))
    log "download failed ($failures in a row)"
    # after 3 failures, show a small notice in the corner
    [ $failures -ge 3 ] && eips 1 1 "$MSG_NO_CONNECTION"
  fi
  battery_notice            # after the image: a Kindle about to run out says so on the door
  keep_awake                # on every pass: an asleep Kindle never updates the door again
  watchdog_beat             # this pass finished: the watchdog keeps being fed
  sleep "$pause"
done
