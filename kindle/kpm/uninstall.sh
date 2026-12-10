#!/bin/sh
# KPM uninstall hook. Before an upgrade KPM runs "sh uninstall.sh upgrade": keep everything, since
# the new install.sh replaces the scripts and keeps config.sh. "sh uninstall.sh" removes inkdoor.
# INKDOOR_KINDLE_ROOT and INKDOOR_UPSTART_JOB only exist for the tests; on the Kindle they are
# /mnt/us and /etc/upstart/inkdoor.conf.
[ "$1" = "upgrade" ] && exit 0
ROOT="${INKDOOR_KINDLE_ROOT:-/mnt/us}"
JOB="${INKDOOR_UPSTART_JOB:-/etc/upstart/inkdoor.conf}"
# The upstart job that starts the display after a restart is on the system partition, read-only
# until mntroot makes it writable.
if [ -f "$JOB" ]; then
  if [ -w "${JOB%/*}" ]; then
    rm -f "$JOB"
  elif mntroot rw >/dev/null 2>&1; then
    rm -f "$JOB"
    mntroot ro >/dev/null 2>&1
  fi
fi
rm -f "$ROOT/documents/inkdoor-start.sh" "$ROOT/documents/inkdoor-test.sh" \
  "$ROOT/documents/inkdoor-kpm.sh"
rm -rf "$ROOT/inkdoor"
