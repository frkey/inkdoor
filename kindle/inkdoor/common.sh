#!/bin/sh
# Shared settings and helpers for the inkdoor scripts on the Kindle.
DIR=/mnt/us/inkdoor
# Strip Windows line endings so config.sh can be edited on any computer
tr -d "\r" < "$DIR/config.sh" > /tmp/inkdoor-config.sh
. /tmp/inkdoor-config.sh
LOG="$DIR/log.txt"
LOCKDIR=/tmp/inkdoor.lock      # holds the PID of the running loop
WATCH="$LOCKDIR/watch"         # "<watcher PID> <loop PID>" of the running power_watch
POWER_SETTLE=5                 # seconds powerd gets to finish a change before power_press looks
WATCHDOG=/dev/watchdog0        # the hardware watchdog (imx2-wdt on a Paperwhite 4, which has no
                               # /dev/watchdog node)
DOG="$LOCKDIR/watchdog"        # "<feeder PID> <loop PID>" of the running watchdog_feed
BEAT="$LOCKDIR/beat"           # the loop's pass count, which watchdog_feed checks for progress
WATCHDOG_FEED=10               # seconds between two feeds (hardware timeouts start at about 30 s)
DISPLAY_ON="$DIR/display-on"   # while it exists, a restart shows the door again (autostart)
AUTOSTART_JOB=/etc/upstart/inkdoor.conf   # the upstart job that runs autostart.sh at boot
AUTOSTART_LOCK=/tmp/inkdoor.autostart     # autostart acts once per boot (/tmp starts empty)
AUTOSTART_WAIT=120             # seconds, from the start of the Kindle interface, in which a press
                               # of the power button keeps the normal Kindle
AUTOSTART_STEP=5               # seconds between two looks for that press
IMG=/tmp/inkdoor.png
HEADERS=/tmp/inkdoor.headers   # the last download's response headers
LIGHT_SAVED="$DIR/light-saved" # the frontlight level from before the night (survives a reboot)
# White-light brightness files of the models where lipc level 0 still glows: Paperwhite 1, then
# Paperwhite 2, Voyage and Paperwhite 3. A fixed list, never a glob: warm-light models turn off at
# lipc level 0, and their amber nodes in /sys/class/backlight must not be touched.
LIGHT_NODES="/sys/devices/system/fl_tps6116x/fl_tps6116x0/fl_intensity /sys/class/backlight/max77696-bl/brightness"

# Guard against bad values in config.sh
case "$INTERVAL" in ''|*[!0-9]*) INTERVAL=300 ;; esac
case "$FULL_REFRESH_EVERY" in ''|*[!0-9]*|0) FULL_REFRESH_EVERY=6 ;; esac
[ "$INTERVAL" -ge 30 ] || INTERVAL=30
# Seconds without a finished pass before watchdog_feed lets the Kindle restart: the longest wait
# between two downloads plus five minutes for a slow Wi-Fi connection and download.
WATCHDOG_STALL=$((INTERVAL + 300))

# Messages. The Kindle's built-in screen font has no accents, so keep them ASCII.
case "$LANGUAGE" in
  pt*)
    MSG_NO_CONNECTION="sem conexao com o PC"
    MSG_AUTOSTART="o inkdoor mostra a porta em"
    MSG_AUTOSTART_SKIP="aperte o botao liga/desliga para usar o Kindle"
    MSG_ADDRESS="Endereco"
    MSG_WIFI="Conectando ao Wi-Fi..."
    MSG_WIFI_FAILED="FALHOU: o Wi-Fi nao conectou"
    MSG_OK="OK! Imagem baixada. Pode usar 'inkdoor - start display'."
    MSG_DOWNLOAD_FAILED="FALHOU: nao consegui baixar a imagem."
    MSG_HINT="Confira o IP em inkdoor/config.sh e se o 'inkdoor serve' esta rodando no PC."
    MSG_KPM_MISSING="O KPM nao esta instalado neste Kindle."
    MSG_KPM_BAD_URL="A URL em inkdoor/config.sh precisa ser http://.../kindle.png"
    MSG_KPM_OK="OK! Para atualizar depois: ;kpm update e ;kpm upgrade na busca."
    MSG_KPM_FAILED="FALHOU: o KPM nao conseguiu instalar o inkdoor."
    MSG_KPM_HINT="Confira a URL em inkdoor/config.sh e se o admin do servidor esta ligado."
    ;;
  *)
    MSG_NO_CONNECTION="cannot reach the computer"
    MSG_AUTOSTART="inkdoor shows the door in"
    MSG_AUTOSTART_SKIP="press the power button to keep the Kindle"
    MSG_ADDRESS="Address"
    MSG_WIFI="Connecting to Wi-Fi..."
    MSG_WIFI_FAILED="FAILED: Wi-Fi did not connect"
    MSG_OK="OK! Image downloaded. You can now use 'inkdoor - start display'."
    MSG_DOWNLOAD_FAILED="FAILED: could not download the image."
    MSG_HINT="Check the IP in inkdoor/config.sh and that 'inkdoor serve' is running on the computer."
    MSG_KPM_MISSING="KPM is not installed on this Kindle."
    MSG_KPM_BAD_URL="URL in inkdoor/config.sh must be http://.../kindle.png"
    MSG_KPM_OK="OK! To update later: ;kpm update, then ;kpm upgrade in the search bar."
    MSG_KPM_FAILED="FAILED: KPM could not install inkdoor."
    MSG_KPM_HINT="Check URL in inkdoor/config.sh and that the server's admin is on."
    ;;
esac

log() {
  # keep the log small: it lives on the Kindle's user storage. 500 lines are about three weeks of
  # keep_awake's hourly power line, so a freeze is still there when someone looks.
  if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 102400 ]; then
    tail -n 500 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
  fi
  echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"
}

# Takes the single-instance lock. mkdir is atomic, so two quick taps cannot start two loops.
# A lock left by a loop that died (without a reboot) is taken over.
take_lock() {
  if mkdir "$LOCKDIR" 2>/dev/null; then
    echo $$ > "$LOCKDIR/pid"
    return 0
  fi
  if kill -0 "$(cat "$LOCKDIR/pid" 2>/dev/null)" 2>/dev/null; then
    return 1
  fi
  echo $$ > "$LOCKDIR/pid"
  return 0
}

is_running() {
  [ -d "$LOCKDIR" ] && kill -0 "$(cat "$LOCKDIR/pid" 2>/dev/null)" 2>/dev/null
}

# Starts loop.sh in the background, detached from the caller, unless the display already runs.
# "inkdoor - start display" and autostart use it.
start_display() {
  is_running && return 0
  if command -v setsid >/dev/null 2>&1; then
    setsid nohup /bin/sh "$DIR/loop.sh" >/dev/null 2>&1 < /dev/null &
  else
    nohup /bin/sh "$DIR/loop.sh" >/dev/null 2>&1 < /dev/null &
  fi
  return 0
}

# Shows the door again after the Kindle restarts. The upstart job from autostart_install runs
# autostart.sh, which calls this, once the Kindle interface has started. It only acts when the
# display was on before the restart ($DISPLAY_ON, which loop.sh creates), and first leaves
# AUTOSTART_WAIT seconds with a note on the screen. A press of the power button in that time (powerd
# then sends goingToScreenSaver and goes to its screen saver) keeps the normal Kindle and removes
# $DISPLAY_ON, so later restarts keep it too, until the display is started again. Time is counted
# in steps, not read from the clock, which the Kindle may set over Wi-Fi meanwhile. Variables start
# with auto_.
autostart() {
  [ -f "$DISPLAY_ON" ] || return 0
  mkdir "$AUTOSTART_LOCK" 2>/dev/null || return 0
  is_running && return 0
  log "autostart: the display was on before the restart; it starts in ${AUTOSTART_WAIT}s unless the power button is pressed"
  auto_waiter=""
  if command -v lipc-wait-event >/dev/null 2>&1; then
    lipc-wait-event -s "$AUTOSTART_WAIT" com.lab126.powerd goingToScreenSaver \
      > "$AUTOSTART_LOCK/press" 2>/dev/null < /dev/null &
    auto_waiter=$!
  fi
  auto_waited=0
  while [ "$auto_waited" -lt "$AUTOSTART_WAIT" ]; do
    if is_running; then                     # someone started it meanwhile: nothing left to do
      [ -n "$auto_waiter" ] && kill "$auto_waiter" 2>/dev/null
      return 0
    fi
    auto_state="$(power_prop state)"
    case "$auto_state" in                   # only a sleep state is a press: anything else, or a
      *[Ss]creen[Ss]aver*|*[Ss]uspend*) auto_asleep=1 ;;   # state that cannot be read, is not
      *) auto_asleep="" ;;
    esac
    if grep -q '^goingToScreenSaver' "$AUTOSTART_LOCK/press" 2>/dev/null || [ -n "$auto_asleep" ]; then
      [ -n "$auto_waiter" ] && kill "$auto_waiter" 2>/dev/null
      rm -f "$DISPLAY_ON"
      log "autostart: the power button was pressed (state=$auto_state), the normal Kindle stays"
      return 0
    fi
    # the note waits for the home screen, and comes back in case the Kindle drew over it
    if [ "$auto_waited" -ge 30 ] && [ $((auto_waited % 15)) -eq 0 ]; then
      eips 1 1 "$MSG_AUTOSTART $((AUTOSTART_WAIT - auto_waited)) s " >/dev/null 2>&1
      eips 1 2 "$MSG_AUTOSTART_SKIP" >/dev/null 2>&1
    fi
    sleep "$AUTOSTART_STEP"
    auto_waited=$((auto_waited + AUTOSTART_STEP))
  done
  [ -n "$auto_waiter" ] && kill "$auto_waiter" 2>/dev/null
  log "autostart: starting the display"
  start_display
}

# The upstart job that runs autostart.sh once the Kindle interface has started. It starts it in
# the background and ends at once, so the boot never waits for it, and does nothing once inkdoor
# is gone from the Kindle's storage (or while the storage is on a computer over USB).
autostart_job() {
  cat <<EOF
# inkdoor: shows the door again after the Kindle restarts, if the display was on before.
# Installed by $DIR/loop.sh. Removing inkdoor with KPM removes it too.
start on started lab126_gui
task
script
  [ -f $DIR/autostart.sh ] || exit 0
  if command -v setsid >/dev/null 2>&1; then
    setsid /bin/sh $DIR/autostart.sh >/dev/null 2>&1 < /dev/null &
  else
    /bin/sh $DIR/autostart.sh >/dev/null 2>&1 < /dev/null &
  fi
end script
EOF
}

# Puts autostart_job in /etc/upstart, unless it is already there as it is. loop.sh calls it on
# every start, so a manual install, a firmware update (which replaces the system partition) or a
# newer job gets it from the next "inkdoor - start display". The system partition is read-only:
# mntroot makes it writable for the copy and read-only again, unless it was writable already. A
# Kindle without upstart (firmware older than 5) gets no autostart. Every path returns 0.
autostart_install() {
  auto_dir="${AUTOSTART_JOB%/*}"
  [ -d "$auto_dir" ] || return 0
  auto_job="$(autostart_job)"
  [ "$(cat "$AUTOSTART_JOB" 2>/dev/null)" = "$auto_job" ] && return 0
  auto_remount=""
  if [ ! -w "$auto_dir" ]; then
    mntroot rw >/dev/null 2>&1 && auto_remount=1
  fi
  if printf '%s\n' "$auto_job" 2>/dev/null > "$AUTOSTART_JOB.tmp" &&
     mv "$AUTOSTART_JOB.tmp" "$AUTOSTART_JOB" 2>/dev/null; then
    log "autostart: installed $AUTOSTART_JOB"
  else
    rm -f "$AUTOSTART_JOB.tmp" 2>/dev/null
    log "autostart: could not install $AUTOSTART_JOB, the display will not start after a restart"
  fi
  sync
  [ -n "$auto_remount" ] && mntroot ro >/dev/null 2>&1
  return 0
}

download() {
  rm -f "$IMG.tmp" "$HEADERS"
  if command -v curl >/dev/null 2>&1; then
    curl -s -f -m 30 -D "$HEADERS" -o "$IMG.tmp" "$URL"
  else
    # -S prints the response headers (on stderr) instead of the progress
    wget -S -T 30 -O "$IMG.tmp" "$URL" 2> "$HEADERS"
  fi
  # only replace the screen with a real PNG
  if [ -s "$IMG.tmp" ] && head -c 4 "$IMG.tmp" | grep -q PNG; then
    mv "$IMG.tmp" "$IMG"
    return 0
  fi
  return 1
}

# Seconds to wait before the next download: what the server asked for (X-Inkdoor-Next: it renders
# again when a meeting starts or ends), at least 30 and at most INTERVAL. An older server sends
# nothing, and the wait is INTERVAL.
next_wait() {
  n="$(sed -n 's/^[[:space:]]*[Xx]-[Ii]nkdoor-[Nn]ext:[[:space:]]*\([0-9][0-9]*\).*/\1/p' \
    "$HEADERS" 2>/dev/null | tail -n 1)"
  case "$n" in
    ''|??????*) echo "$INTERVAL"; return ;;    # nothing, or too long to be a real wait
  esac
  [ "$n" -ge 30 ] || n=30
  [ "$n" -le "$INTERVAL" ] || n=$INTERVAL
  echo "$n"
}

# Follows the server's X-Inkdoor-Light (a night schedule): "off" saves the frontlight level once and
# turns the light off, "on" brings the saved level back. Anything else, or an older server that
# sends nothing, leaves the light alone. POSIX sh has no "local": every variable starts with light_
# so the loop's own variables are safe, and every path returns 0.
apply_light() {
  light_value="$(sed -n 's/^[[:space:]]*[Xx]-[Ii]nkdoor-[Ll]ight:[[:space:]]*\([a-z]*\).*/\1/p' \
    "$HEADERS" 2>/dev/null | tail -n 1)"
  case "$light_value" in
    off) light_turn_off ;;
    on) light_restore ;;
  esac
  return 0
}

light_turn_off() {
  light_level="$(lipc-get-prop com.lab126.powerd flIntensity 2>/dev/null)"
  case "$light_level" in ''|*[!0-9]*) light_level="" ;; esac
  light_saved="$(cat "$LIGHT_SAVED" 2>/dev/null)"
  case "$light_saved" in
    ''|*[!0-9]*)
      # nothing saved yet, or a file that is not a level (a write cut short). A light turned off
      # without a saved level could never be brought back: leave it alone
      [ -n "$light_level" ] || return 0
      if [ "$light_level" = "0" ]; then
        # already at 0: nothing to bring back, and saving 0 would make the morning restore darkness
        rm -f "$LIGHT_SAVED"
      elif echo "$light_level" > "$LIGHT_SAVED"; then
        log "light off (saved level $light_level)"
      else
        rm -f "$LIGHT_SAVED"
        return 0
      fi
      ;;
  esac
  if [ "$light_level" != "0" ]; then
    # sysfs only after powerd agrees on 0, so the morning's level is a real change for it
    lipc-set-prop com.lab126.powerd flIntensity 0 >/dev/null 2>&1 || return 0
  fi
  for light_node in $LIGHT_NODES; do
    [ -w "$light_node" ] || continue
    [ "$(cat "$light_node" 2>/dev/null)" = "0" ] && continue
    echo 0 2>/dev/null > "$light_node"
  done
  return 0
}

light_restore() {
  [ -f "$LIGHT_SAVED" ] || return 0
  light_level="$(cat "$LIGHT_SAVED" 2>/dev/null)"
  case "$light_level" in
    ''|*[!0-9]*) rm -f "$LIGHT_SAVED"; return 0 ;;   # not a level: nothing to bring back
  esac
  # on a failure the file stays, and the next download tries again
  lipc-set-prop com.lab126.powerd flIntensity "$light_level" >/dev/null 2>&1 || return 0
  rm -f "$LIGHT_SAVED"
  log "light on (level $light_level)"
  return 0
}

# Keeps the Kindle awake. loop.sh sets preventScreenSaver once, but the system can set it back to 0
# (contentpackd does after updating fonts), and then powerd sleeps when its 10-minute idle timer
# runs out: Wi-Fi and the light go off and the door keeps its last image until a restart. So every
# pass restarts that timer and sets the property again when it is not 1. powerd's state goes to the
# log when it changes, and at least once an hour, so a frozen door shows when it stopped and whether
# it was charging. It also starts power_watch and watchdog_feed again when they stopped. Variables
# start with power_ (no "local" in POSIX sh); POWER_SEEN and POWER_LOGGED keep what was last logged
# between passes. Every path returns 0.
keep_awake() {
  power_state="$(power_prop state)"
  power_prevent="$(power_prop preventScreenSaver)"
  power_battery="$(power_prop battLevel)"
  power_charging="$(power_prop isCharging)"
  # the battery counts as a change once per ten points, so a slow discharge logs a line per step
  case "$power_battery" in
    ''|*[!0-9]*) power_step="?" ;;
    *) power_step=$((power_battery / 10)) ;;
  esac
  power_seen="$power_state $power_prevent $power_charging $power_step"
  power_now="$(date +%s 2>/dev/null)"
  case "$power_now" in ''|*[!0-9]*) power_now=0 ;; esac
  power_age=$((power_now - ${POWER_LOGGED:-0}))
  # a clock set back (a negative age) also logs, so the hourly line cannot stop for good
  if [ "$power_seen" != "$POWER_SEEN" ] || [ "$power_age" -ge 3600 ] || [ "$power_age" -lt 0 ]; then
    log "power: state=$power_state prevent=$power_prevent battery=$power_battery charging=$power_charging"
    POWER_SEEN=$power_seen
    POWER_LOGGED=$power_now
  fi
  lipc-set-prop com.lab126.powerd touchScreenSaverTimeout 1 >/dev/null 2>&1
  if [ "$power_prevent" != "1" ]; then
    lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1
  fi
  power_watch_start
  watchdog_start
  return 0
}

# One powerd property, as letters and digits only (it goes into the log), or "?" when unreadable.
power_prop() {
  power_value="$(lipc-get-prop com.lab126.powerd "$1" 2>/dev/null | tr -cd 'A-Za-z0-9')"
  echo "${power_value:-?}"
}

# Starts power_watch in the background for this loop, unless it is already running. loop.sh calls
# it once the framework is stopped, and keep_awake on every pass, so a watcher that stopped (its
# lipc-wait-event ended) comes back within a pass. A watcher left by a loop that died is replaced.
power_watch_start() {
  [ -d "$LOCKDIR" ] || return 0             # only under the display, which holds the lock
  command -v lipc-wait-event >/dev/null 2>&1 || return 0
  power_running="$(cat "$WATCH" 2>/dev/null)"
  power_pid="${power_running%% *}"
  case "$power_pid" in ''|*[!0-9]*) power_pid="" ;; esac
  if [ -n "$power_pid" ] && kill -0 "$power_pid" 2>/dev/null; then
    [ "${power_running#* }" = "$$" ] && return 0
    kill "$power_pid" 2>/dev/null
  fi
  # A subshell, not a redirected function call: ash and dash keep copies of the caller's output on
  # spare descriptors around a function call, and the background process would hold them open.
  ( power_watch "$$" ) >/dev/null 2>&1 < /dev/null &
  echo "$! $$" > "$WATCH"
  return 0
}

# Watches powerd while the display runs (loop.sh's PID in $1). keep_awake only looks once a pass,
# and when the whole Kindle stops, the system log after its last 15-minute rotation is lost. So
# powerd's sleep and wake events go to the log as they happen, synced to storage, with powerd's
# argument: for goingToScreenSaver 2 is the power button, 3 the idle timer, 4 a magnetic cover.
# Then it brings the Kindle back: powerd follows a press out of the screen saver, about a minute
# before it gets ready to suspend. readyToSuspend gets one more press; powerd repeats that event
# every few seconds until it suspends, so only the first of a row is logged. Events sent as the
# Kindle suspends arrive when it wakes up (the argument of wakeupFromSuspend is the seconds asleep).
# A one-off RTC wakeup set from lipc-set-prop did not wake a Paperwhite 4, so there is none.
# Battery and timer events are not logged. It stops with its loop.
power_watch() {
  power_loop=$1
  lipc-wait-event -m -s 0 com.lab126.powerd '*' 2>/dev/null |
    while read -r power_event power_arg power_rest; do
      kill -0 "$power_loop" 2>/dev/null || break
      power_arg="$(printf '%s' "$power_arg" | tr -cd 'A-Za-z0-9')"
      power_line="power event: $power_event${power_arg:+ $power_arg}"
      case "$power_event" in
        readyToSuspend)
          [ "$power_ready" = 1 ] && continue
          power_ready=1
          power_log "$power_line"
          power_press
          ;;
        goingToScreenSaver|wakeupFromSuspend)
          power_ready=0
          power_log "$power_line"
          power_press
          ;;
        outOfScreenSaver|suspending)
          power_ready=0
          power_log "$power_line"
          ;;
      esac
    done
}

# Brings the Kindle back to active with powerd's powerButton property, a press of the power button.
# powerd follows it out of the screen saver even with preventScreenSaver at 1; in the active state
# (with the framework stopped) it does nothing, and it is only sent when the state is not active.
# Once active, the last image goes back on the screen, over whatever the screen saver drew.
power_press() {
  sleep "$POWER_SETTLE"
  [ "$(power_prop state)" = "active" ] && return 0
  lipc-set-prop -i com.lab126.powerd powerButton 1 >/dev/null 2>&1
  power_result=$?
  sleep "$POWER_SETTLE"
  power_state="$(power_prop state)"
  power_log "power: pressed the power button (exit $power_result), state=$power_state"
  if [ "$power_state" = "active" ] && [ -s "$IMG" ]; then
    eips -f -g "$IMG" >/dev/null 2>&1
  fi
  return 0
}

# A log line written to storage at once: the Kindle may suspend or stop right after it. It only
# appends: trimming is left to the loop's log(), so two processes never rewrite the file together.
power_log() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"
  sync
}

# Starts watchdog_feed in the background for this loop, unless it is already running. Like
# power_watch_start, loop.sh calls it once the framework is stopped and keep_awake on every pass.
# Without the display's lock, or without a watchdog device, nothing happens: such a Kindle runs the
# display without one. The device takes one holder at a time, so a feeder left by a loop that died
# is stopped first, and given a few seconds to let go.
watchdog_start() {
  [ -d "$LOCKDIR" ] || return 0
  [ -c "$WATCHDOG" ] || return 0            # opening a missing node would create a plain file
  dog_running="$(cat "$DOG" 2>/dev/null)"
  dog_pid="${dog_running%% *}"
  case "$dog_pid" in ''|*[!0-9]*) dog_pid="" ;; esac
  if [ -n "$dog_pid" ] && kill -0 "$dog_pid" 2>/dev/null; then
    [ "${dog_running#* }" = "$$" ] && return 0
    kill "$dog_pid" 2>/dev/null
    dog_wait=0
    while [ "$dog_wait" -lt 5 ] && kill -0 "$dog_pid" 2>/dev/null; do
      sleep 1
      dog_wait=$((dog_wait + 1))
    done
  fi
  ( watchdog_feed "$$" ) >/dev/null 2>&1 < /dev/null &      # a subshell: see power_watch_start
  echo "$! $$" > "$DOG"
  return 0
}

# Feeds the hardware watchdog while the display runs (loop.sh's PID in $1), so a Kindle that stops
# responding restarts by itself instead of keeping an old status on the door. On a Paperwhite 4 the
# restart comes about 2 minutes after the last feed, even when the whole system hangs. It only
# feeds while the loop shows progress (the count watchdog_beat writes changes within
# WATCHDOG_STALL seconds), so a loop stuck in one command ends in a restart too. When the loop is
# gone or stuck, it writes a line and ends without the magic "V": the kernel then keeps the
# watchdog running and the Kindle restarts. Nothing writes the "V" while the display runs, and the
# display only ever stops with a restart. Time is counted in feeds, not read from the clock, so a
# clock that jumps (the Kindle sets it over Wi-Fi) or a suspend does not count toward
# WATCHDOG_STALL; on a model whose watchdog keeps running in suspend, the hardware may still
# restart a suspended Kindle, which also takes the old status off the door. The
# device stays on descriptor 3, closed for the commands it runs, so a leftover sleep never holds
# it. Only watchdog_start calls it, after checking the device. Variables start with dog_.
watchdog_feed() {
  dog_loop=$1
  exec 3>"$WATCHDOG" || exit 0              # in the background: a failed open just ends it
  power_log "watchdog: on ($WATCHDOG)"
  dog_seen=""
  dog_still=0
  while kill -0 "$dog_loop" 2>/dev/null; do
    dog_beat="$(cat "$BEAT" 2>/dev/null 3>&-)"
    if [ "$dog_beat" != "$dog_seen" ]; then
      dog_seen=$dog_beat
      dog_still=0
    else
      dog_still=$((dog_still + WATCHDOG_FEED))
      if [ "$dog_still" -gt "$WATCHDOG_STALL" ]; then
        power_log "watchdog: no pass of the display for ${dog_still}s, letting the Kindle restart"
        exit 0
      fi
    fi
    printf x >&3
    sleep "$WATCHDOG_FEED" 3>&-
  done
  power_log "watchdog: the display stopped, letting the Kindle restart"
}

# Counts the loop's passes in $BEAT for watchdog_feed. loop.sh calls it after every pass, whether
# the download worked or not: a server that is down is no reason to restart the Kindle.
watchdog_beat() {
  DOG_BEATS=$((${DOG_BEATS:-0} + 1))
  echo "$DOG_BEATS" 2>/dev/null > "$BEAT"
  return 0
}

ensure_wifi() {
  lipc-set-prop com.lab126.wifid enable 1 >/dev/null 2>&1
  i=0
  while [ $i -lt 30 ]; do
    [ "$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)" = "CONNECTED" ] && return 0
    sleep 2
    i=$((i + 1))
  done
  return 1
}
