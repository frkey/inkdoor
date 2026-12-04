#!/bin/sh
# Shared settings and helpers for the inkdoor scripts on the Kindle.
DIR=/mnt/us/inkdoor
# Strip Windows line endings so config.sh can be edited on any computer
tr -d "\r" < "$DIR/config.sh" > /tmp/inkdoor-config.sh
. /tmp/inkdoor-config.sh
LOG="$DIR/log.txt"
LOCKDIR=/tmp/inkdoor.lock      # holds the PID of the running loop
WATCH="$LOCKDIR/watch"         # "<watcher PID> <loop PID>" of the running power_watch
POWER_ALARM=60                 # seconds a suspended Kindle sleeps before powerd wakes it
POWER_SETTLE=5                 # seconds powerd gets to finish a change before power_press looks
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

# Messages. The Kindle's built-in screen font has no accents, so keep them ASCII.
case "$LANGUAGE" in
  pt*)
    MSG_NO_CONNECTION="sem conexao com o PC"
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
# it was charging. It also starts power_watch again when it stopped. Variables start with power_
# (no "local" in POSIX sh); POWER_SEEN and POWER_LOGGED keep what was last logged between passes.
# Every path returns 0.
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
  power_watch "$$" >/dev/null 2>&1 < /dev/null &
  echo "$! $$" > "$WATCH"
  return 0
}

# Watches powerd while the display runs (loop.sh's PID in $1). keep_awake only looks once a pass,
# and when the whole Kindle stops, the system log after its last 15-minute rotation is lost. So
# powerd's sleep and wake events go to the log as they happen, synced to storage, with powerd's
# argument: for goingToScreenSaver 2 is the power button, 3 the idle timer, 4 a magnetic cover.
# Then it brings the Kindle back. powerd follows a press out of the screen saver, and accepts an
# RTC wakeup only while ready to suspend: it repeats readyToSuspend every few seconds until it
# suspends, so the alarm is set every time but logged once. A Kindle that suspends anyway wakes up
# POWER_ALARM seconds later into the screen saver, and wakeupFromSuspend brings it back again.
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
          lipc-set-prop -i com.lab126.powerd rtcWakeup "$POWER_ALARM" >/dev/null 2>&1
          power_alarm=$?
          [ "$power_ready" = 1 ] && continue
          power_ready=1
          power_log "$power_line"
          power_log "power: wakeup alarm in ${POWER_ALARM}s (exit $power_alarm)"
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
