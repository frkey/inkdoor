"""The Kindle's shell helpers (kindle/inkdoor/common.sh), run with sh on this computer."""
import os
import shutil
import signal
import subprocess
import sys
import time

import pytest

FOLDER = os.path.join(os.path.dirname(__file__), "..", "kindle", "inkdoor")


def run(tmp_path, script, interval=300, path_dirs=(), watchdog=None, language="en-US"):
    """Sources common.sh with its Kindle folders moved into tmp_path, then runs ``script``.

    The watchdog device becomes ``watchdog``, or tmp_path/watchdog0 (not a device) by default.
    """
    home = tmp_path / "inkdoor"
    home.mkdir(exist_ok=True)
    with open(os.path.join(FOLDER, "config.sh")) as f:
        config = f.read().replace("INTERVAL=300", f"INTERVAL={interval}")
        config = config.replace('LANGUAGE="en-US"', f'LANGUAGE="{language}"')
    (home / "config.sh").write_text(config)
    with open(os.path.join(FOLDER, "common.sh")) as f:
        # /tmp first: tmp_path itself is under /tmp on Linux, and must not be replaced again
        common = f.read().replace("/tmp/", f"{tmp_path}/").replace("/mnt/us/inkdoor", str(home))
        common = common.replace("/sys/", f"{tmp_path}/sys/")
        common = common.replace("/etc/upstart/", f"{tmp_path}/etc/upstart/")
        common = common.replace("/dev/watchdog0", watchdog or f"{tmp_path}/watchdog0")
    (home / "common.sh").write_text(common)
    # LC_ALL=C as on the Kindle: a UTF-8 locale makes some greps skip the PNG's binary header
    env = {**os.environ, "LC_ALL": "C",
           "PATH": os.pathsep.join([*map(str, path_dirs), os.environ["PATH"]])}
    # the timeout turns a background helper that holds the output pipes (so the shell is never
    # reaped and still looks alive) into a quick failure instead of a test run of half an hour
    return subprocess.run(["sh", "-c", f'. "{home}/common.sh"; {script}'], env=env, cwd=tmp_path,
                          capture_output=True, text=True, check=True, timeout=60).stdout.strip()


@pytest.mark.parametrize("headers, expected", [
    ("HTTP/1.1 200 OK\r\nX-Inkdoor-Next: 95\r\nContent-Type: image/png\r\n\r\n", "95"),
    ("HTTP/1.1 200 OK\r\nx-inkdoor-next: 120\r\n\r\n", "120"),       # any case
    ("  HTTP/1.1 200 OK\n  X-Inkdoor-Next: 61\n", "61"),              # wget -S indents headers
    ("HTTP/1.1 200 OK\r\nX-Inkdoor-Next: 3\r\n\r\n", "30"),          # never sooner than 30 s
    ("HTTP/1.1 200 OK\r\nX-Inkdoor-Next: 9000\r\n\r\n", "300"),      # never later than INTERVAL
    ("HTTP/1.1 200 OK\r\nX-Inkdoor-Next: 99999999999999999999\r\n\r\n", "300"),
    ("HTTP/1.1 200 OK\r\nX-Inkdoor-Next: soon\r\n\r\n", "300"),
    ("HTTP/1.1 200 OK\r\nContent-Type: image/png\r\n\r\n", "300"),   # an older server
])
def test_next_wait_follows_the_server_within_limits(tmp_path, headers, expected):
    (tmp_path / "inkdoor.headers").write_text(headers)
    assert run(tmp_path, "next_wait") == expected


def test_next_wait_without_a_download_is_the_interval(tmp_path):
    assert run(tmp_path, "next_wait", interval=600) == "600"


def test_download_keeps_the_response_headers(tmp_path):
    # a stand-in curl that answers like the server: headers to -D, a PNG to -o
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "curl").write_text('''#!/bin/sh
while [ $# -gt 0 ]; do
  case "$1" in
    -D) printf 'HTTP/1.1 200 OK\\r\\nX-Inkdoor-Next: 75\\r\\n\\r\\n' > "$2"; shift ;;
    -o) printf '\\211PNG\\r\\n' > "$2"; shift ;;
    -m) shift ;;
  esac
  shift
done
''')
    (bin_dir / "curl").chmod(0o755)
    assert run(tmp_path, "download && next_wait", path_dirs=[bin_dir]) == "75"
    assert (tmp_path / "inkdoor.png").read_bytes().startswith(b"\x89PNG")


# --- night light: apply_light -----------------------------------------------------------------

LIPC_GET = """#!/bin/sh
cat "{root}/level"
"""
LIPC_SET = """#!/bin/sh
[ -e "{root}/fail-set" ] && exit 1
echo "$*" >> "{root}/calls"
for last in "$@"; do :; done
echo "$last" > "{root}/level"
"""


@pytest.fixture
def lipc(tmp_path):
    """Stand-in lipc tools: get prints tmp_path/level, set records its call and stores the level."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("lipc-get-prop", LIPC_GET), ("lipc-set-prop", LIPC_SET)):
        (bin_dir / name).write_text(body.format(root=tmp_path))
        (bin_dir / name).chmod(0o755)
    (tmp_path / "level").write_text("12\n")
    return bin_dir


@pytest.fixture
def nodes(tmp_path):
    """Brightness files: the two in LIGHT_NODES (PW2/Voyage/PW3, PW1) and an amber node."""
    paths = {"pw2": "sys/class/backlight/max77696-bl/brightness",
             "pw1": "sys/devices/system/fl_tps6116x/fl_tps6116x0/fl_intensity",
             "amber": "sys/class/backlight/fp9966-bl0/brightness"}
    found = {}
    for key, rel in paths.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True)
        path.write_text("10\n")
        found[key] = path
    return found


def read(path):
    return path.read_text().strip()


def light_headers(tmp_path, value):
    (tmp_path / "inkdoor.headers").write_text(f"HTTP/1.1 200 OK\r\nX-Inkdoor-Light: {value}\r\n\r\n")


def saved(tmp_path):
    return tmp_path / "inkdoor" / "light-saved"


def save(tmp_path, text):
    (tmp_path / "inkdoor").mkdir(exist_ok=True)
    saved(tmp_path).write_text(text)


def test_light_off_saves_the_level_once_and_turns_everything_off(tmp_path, lipc, nodes):
    light_headers(tmp_path, "off")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert read(saved(tmp_path)) == "12"
    assert (tmp_path / "calls").read_text() == "com.lab126.powerd flIntensity 0\n"
    assert read(nodes["pw2"]) == read(nodes["pw1"]) == "0"
    assert read(nodes["amber"]) == "10"                    # warm-light nodes are never touched
    assert "light off (saved level 12)" in (tmp_path / "inkdoor" / "log.txt").read_text()


def test_a_night_reboot_keeps_the_day_level(tmp_path, lipc, nodes):        # Review Focus 1
    save(tmp_path, "12\n")
    (tmp_path / "level").write_text("0\n")                 # powerd stored 0 before the reboot
    light_headers(tmp_path, "off")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert read(saved(tmp_path)) == "12"
    light_headers(tmp_path, "on")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert read(tmp_path / "level") == "12"
    assert not saved(tmp_path).exists()
    assert "light on (level 12)" in (tmp_path / "inkdoor" / "log.txt").read_text()


def test_light_off_at_level_0_skips_lipc_but_still_darkens_sysfs(tmp_path, lipc, nodes):
    save(tmp_path, "12\n")
    (tmp_path / "level").write_text("0\n")
    light_headers(tmp_path, "off")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert not (tmp_path / "calls").exists()
    assert read(nodes["pw2"]) == read(nodes["pw1"]) == "0"


def test_light_off_leaves_sysfs_alone_when_lipc_fails(tmp_path, lipc, nodes):
    (tmp_path / "fail-set").write_text("")
    light_headers(tmp_path, "off")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert read(saved(tmp_path)) == "12"                   # kept for the morning
    assert {read(p) for p in nodes.values()} == {"10"}


def test_light_on_without_a_saved_level_changes_nothing(tmp_path, lipc, nodes):
    light_headers(tmp_path, "on")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert not (tmp_path / "calls").exists()
    assert {read(p) for p in nodes.values()} == {"10"}


def test_light_on_keeps_the_saved_level_when_lipc_fails(tmp_path, lipc):
    save(tmp_path, "12\n")
    (tmp_path / "fail-set").write_text("")
    light_headers(tmp_path, "on")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert read(saved(tmp_path)) == "12"


def test_light_on_drops_a_saved_file_that_is_not_a_level(tmp_path, lipc):
    save(tmp_path, "garbage\n")
    light_headers(tmp_path, "on")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert not saved(tmp_path).exists() and not (tmp_path / "calls").exists()


@pytest.mark.parametrize("raw", [
    "HTTP/1.1 200 OK\r\nContent-Type: image/png\r\n\r\n",       # an older server
    "HTTP/1.1 200 OK\r\nX-Inkdoor-Light: dim\r\n\r\n",
    "HTTP/1.1 200 OK\r\nX-Inkdoor-Light: OFF\r\n\r\n",          # values are lowercase
])
def test_light_ignores_missing_or_unknown_headers(tmp_path, lipc, nodes, raw):
    (tmp_path / "inkdoor.headers").write_text(raw)
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert not (tmp_path / "calls").exists() and not saved(tmp_path).exists()
    assert {read(p) for p in nodes.values()} == {"10"}


def test_light_without_a_download_changes_nothing(tmp_path, lipc, nodes):
    run(tmp_path, "apply_light", path_dirs=[lipc])         # no headers file at all
    assert not (tmp_path / "calls").exists() and not saved(tmp_path).exists()


@pytest.mark.parametrize("answer", ["", "abc", "-1"])
def test_light_off_without_a_readable_level_changes_nothing(tmp_path, lipc, nodes, answer):
    (tmp_path / "level").write_text(answer)
    light_headers(tmp_path, "off")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert not (tmp_path / "calls").exists() and not saved(tmp_path).exists()
    assert {read(p) for p in nodes.values()} == {"10"}


def test_light_off_without_lipc_changes_nothing(tmp_path, nodes):
    light_headers(tmp_path, "off")
    run(tmp_path, "apply_light")                           # a Kindle without lipc on PATH
    assert not saved(tmp_path).exists()
    assert {read(p) for p in nodes.values()} == {"10"}


@pytest.mark.parametrize("raw", [
    "HTTP/1.1 200 OK\r\nx-inkdoor-light: off\r\n\r\n",          # any case
    "  HTTP/1.1 200 OK\n  X-Inkdoor-Light: off\n",                # wget -S indents headers
])
def test_light_reads_both_header_formats(tmp_path, lipc, raw):
    (tmp_path / "inkdoor.headers").write_text(raw)
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert read(saved(tmp_path)) == "12" and read(tmp_path / "level") == "0"


def test_light_keeps_the_loops_variables(tmp_path, lipc):
    light_headers(tmp_path, "off")
    out = run(tmp_path, 'count=7; failures=2; pause=60; n=5; apply_light; '
                        'echo "$count $failures $pause $n"', path_dirs=[lipc])
    assert out == "7 2 60 5"


@pytest.mark.parametrize("bad", ["", "garbage\n"])
def test_light_off_replaces_a_saved_file_that_is_not_a_level(tmp_path, lipc, nodes, bad):
    save(tmp_path, bad)                                    # e.g. a write that failed on full storage
    light_headers(tmp_path, "off")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert read(saved(tmp_path)) == "12"
    light_headers(tmp_path, "on")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert read(tmp_path / "level") == "12"                # the morning still brings it back


def test_light_off_never_saves_a_level_of_0(tmp_path, lipc, nodes):
    # with no valid saved level and the light already at 0 there is nothing to bring back; saving 0
    # would make the morning "restore" darkness (e.g. after a save lost to a power cut)
    (tmp_path / "level").write_text("0\n")
    light_headers(tmp_path, "off")
    run(tmp_path, "apply_light", path_dirs=[lipc])
    assert not saved(tmp_path).exists() and not (tmp_path / "calls").exists()
    assert read(nodes["pw2"]) == read(nodes["pw1"]) == "0"


# --- staying awake: keep_awake ----------------------------------------------------------------

POWERD_GET = """#!/bin/sh
[ "$1" = com.lab126.powerd ] && [ -f "{root}/powerd/$2" ] || exit 1
cat "{root}/powerd/$2"
"""
POWERD_SET = """#!/bin/sh
[ -e "{root}/fail-set" ] && exit 1
echo "$*" >> "{root}/calls"
[ "$2" = preventScreenSaver ] && echo "$3" > "{root}/powerd/preventScreenSaver"
# a press brings powerd back to active, unless the test says powerd ignores it
[ "$3" = powerButton ] && [ ! -e "{root}/press-ignored" ] && echo active > "{root}/powerd/state"
exit 0
"""
# date +%s reads tmp_path/now, so the hourly line can be tested; other formats are the real date's
FAKE_DATE = """#!/bin/sh
if [ "$1" = "+%s" ]; then cat "{root}/now"; else exec "{date}" "$@"; fi
"""


@pytest.fixture
def powerd(tmp_path):
    """Stand-in lipc tools answering powerd's properties from tmp_path/powerd/<name>."""
    bin_dir = tmp_path / "powerd-bin"
    bin_dir.mkdir()
    for name, body in (("lipc-get-prop", POWERD_GET), ("lipc-set-prop", POWERD_SET),
                       ("date", FAKE_DATE)):
        (bin_dir / name).write_text(body.format(root=tmp_path, date=shutil.which("date")))
        (bin_dir / name).chmod(0o755)
    props = tmp_path / "powerd"
    props.mkdir()
    for name, value in (("state", "active"), ("preventScreenSaver", "1"), ("battLevel", "100"),
                        ("isCharging", "1")):
        (props / name).write_text(value + "\n")
    (tmp_path / "now").write_text("1000000\n")
    return bin_dir


def power_lines(tmp_path):
    log = tmp_path / "inkdoor" / "log.txt"
    text = log.read_text() if log.exists() else ""
    return [line.split(" ", 2)[2] for line in text.splitlines() if " power: " in line]


def calls(tmp_path):
    path = tmp_path / "calls"
    return path.read_text().splitlines() if path.exists() else []


def test_keep_awake_sets_the_property_back_when_something_cleared_it(tmp_path, powerd):
    # contentpackd sets preventScreenSaver to 0 after updating fonts, whatever it was before
    (tmp_path / "powerd" / "preventScreenSaver").write_text("0\n")
    run(tmp_path, "keep_awake", path_dirs=[powerd])
    assert "com.lab126.powerd preventScreenSaver 1" in calls(tmp_path)
    assert read(tmp_path / "powerd" / "preventScreenSaver") == "1"
    assert power_lines(tmp_path) == ["power: state=active prevent=0 battery=100 charging=1"]


def test_keep_awake_restarts_the_idle_timer_on_every_pass(tmp_path, powerd):
    run(tmp_path, "keep_awake; keep_awake", path_dirs=[powerd])
    assert calls(tmp_path) == ["com.lab126.powerd touchScreenSaverTimeout 1"] * 2


def test_keep_awake_logs_changes_not_every_pass(tmp_path, powerd):
    run(tmp_path, "keep_awake; keep_awake; echo 0 > powerd/isCharging; keep_awake; keep_awake; "
                  "echo screenSaver > powerd/state; keep_awake", path_dirs=[powerd])
    assert power_lines(tmp_path) == ["power: state=active prevent=1 battery=100 charging=1",
                                     "power: state=active prevent=1 battery=100 charging=0",
                                     "power: state=screenSaver prevent=1 battery=100 charging=0"]


def test_keep_awake_logs_the_battery_in_steps_of_ten(tmp_path, powerd):
    steps = "; ".join(f"echo {level} > powerd/battLevel; keep_awake" for level in (95, 91, 89, 80, 79))
    run(tmp_path, steps, path_dirs=[powerd])
    assert [line.split()[3] for line in power_lines(tmp_path)] == [
        "battery=95", "battery=89", "battery=79"]


def test_keep_awake_logs_once_an_hour_when_nothing_changes(tmp_path, powerd):
    run(tmp_path, "keep_awake; echo 1003599 > now; keep_awake; echo 1003600 > now; keep_awake; "
                  "echo 1003000 > now; keep_awake",            # a clock set back also logs
        path_dirs=[powerd])
    assert len(power_lines(tmp_path)) == 3


def test_keep_awake_tries_again_when_setting_the_property_fails(tmp_path, powerd):
    (tmp_path / "powerd" / "preventScreenSaver").write_text("0\n")
    (tmp_path / "fail-set").write_text("")
    run(tmp_path, "keep_awake; rm fail-set; keep_awake", path_dirs=[powerd])
    assert calls(tmp_path) == ["com.lab126.powerd touchScreenSaverTimeout 1",
                               "com.lab126.powerd preventScreenSaver 1"]


def test_keep_awake_logs_only_letters_and_digits(tmp_path, powerd):
    (tmp_path / "powerd" / "state").write_text("active\r\n")
    (tmp_path / "powerd" / "battLevel").write_text(" 87 %\n")
    (tmp_path / "powerd" / "isCharging").write_text("1; rm -rf /\n")
    run(tmp_path, "keep_awake", path_dirs=[powerd])
    assert power_lines(tmp_path) == ["power: state=active prevent=1 battery=87 charging=1rmrf"]


def test_keep_awake_without_lipc_still_returns(tmp_path):
    assert run(tmp_path, "keep_awake && echo ok") == "ok"        # a Kindle without lipc on PATH
    assert power_lines(tmp_path) == ["power: state=? prevent=? battery=? charging=?"]


def test_keep_awake_keeps_the_loops_variables(tmp_path, powerd):
    out = run(tmp_path, 'count=7; failures=2; pause=60; n=5; i=3; keep_awake; '
                        'echo "$count $failures $pause $n $i"', path_dirs=[powerd])
    assert out == "7 2 60 5 3"


def test_the_loop_keeps_the_kindle_awake_on_every_pass():
    # after the download's if/else, so a failed download (no Wi-Fi, server down) also keeps it awake
    with open(os.path.join(FOLDER, "loop.sh")) as f:
        lines = [line.strip() for line in f]
    end = lines.index("done")
    assert lines[end - 1] == 'sleep "$pause"'
    assert lines[end - 2].startswith("watchdog_beat")      # every pass counts, failed or not
    assert lines[end - 3].startswith("keep_awake")
    assert lines[end - 4] == "fi"


@pytest.mark.parametrize("helper", ["power_watch_start", "watchdog_start"])
def test_the_loop_starts_its_helpers_once_the_framework_is_stopped(helper):
    with open(os.path.join(FOLDER, "loop.sh")) as f:
        lines = [line.strip() for line in f]
    start = next(i for i, line in enumerate(lines) if line.startswith(helper))
    stop = next(i for i, line in enumerate(lines) if line.startswith("stop lab126_gui"))
    assert stop < start < lines.index("while true; do")


# --- powerd's sleep events: power_watch -------------------------------------------------------

LIPC_WAIT = """#!/bin/sh
echo "$*" >> "{root}/waits"
[ -f "{root}/events" ] && cat "{root}/events"
# a blocking stand-in records its PID (it stays the same process) so the fixture can stop it
[ -f "{root}/block" ] && echo $$ >> "{root}/blocking" && exec "{sleep}" 30
exit 0
"""
FAKE_EIPS = """#!/bin/sh
echo "$*" >> "{root}/eips"
"""
FAKE_SYNC = """#!/bin/sh
wc -l < "{root}/inkdoor/log.txt" >> "{root}/syncs"
"""


@pytest.fixture
def watch(tmp_path, powerd):
    """powerd plus a stand-in lipc-wait-event that prints tmp_path/events, eips and sync."""
    for name, body in (("lipc-wait-event", LIPC_WAIT), ("eips", FAKE_EIPS), ("sync", FAKE_SYNC)):
        (powerd / name).write_text(body.format(root=tmp_path, sleep=shutil.which("sleep")))
        (powerd / name).chmod(0o755)
    yield powerd
    # stop what a blocking test left running; processes that already ended may have a reused PID
    pids = lines(tmp_path / "blocking")
    if pids:
        pids += [line.split()[0] for line in lines(tmp_path / "inkdoor.lock" / "watch")]
    for pid in pids:
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (OSError, ValueError):
            pass


def lines(path):
    return path.read_text().splitlines() if path.exists() else []


def log_lines(tmp_path):
    return [line.split(" ", 2)[2] for line in lines(tmp_path / "inkdoor" / "log.txt")]


def watch_events(tmp_path, bin_dir, events, state="screenSaver", loop="$$"):
    """Runs power_watch over ``events`` with powerd in ``state``, for the loop with PID ``loop``."""
    (tmp_path / "events").write_text("".join(event + "\n" for event in events))
    (tmp_path / "powerd" / "state").write_text(state + "\n")
    run(tmp_path, f"POWER_SETTLE=0; power_watch {loop}", path_dirs=[bin_dir])


def dead_pid():
    process = subprocess.Popen(["true"])
    process.wait()
    return process.pid


PRESSED = "power: pressed the power button (exit 0), state=active"
PRESS = "-i com.lab126.powerd powerButton 1"


def test_power_watch_brings_the_kindle_back_from_the_screen_saver(tmp_path, watch):
    (tmp_path / "inkdoor.png").write_bytes(b"\x89PNG\r\n")
    watch_events(tmp_path, watch, ["goingToScreenSaver 3"])
    assert log_lines(tmp_path) == ["power event: goingToScreenSaver 3", PRESSED]
    assert calls(tmp_path) == [PRESS]
    assert lines(tmp_path / "eips") == [f"-f -g {tmp_path}/inkdoor.png"]   # the door, not a saver
    # each line reaches storage before the next step: the Kindle may stop right after it
    assert [int(n) for n in lines(tmp_path / "syncs")] == [1, 2]


def test_power_watch_leaves_an_active_kindle_alone(tmp_path, watch):
    # a press in the active state does nothing on the Kindle, but there is no reason to send one
    watch_events(tmp_path, watch, ["goingToScreenSaver 2"], state="active")
    assert log_lines(tmp_path) == ["power event: goingToScreenSaver 2"]
    assert calls(tmp_path) == []


def test_power_watch_logs_a_press_that_did_not_bring_it_back(tmp_path, watch):
    (tmp_path / "inkdoor.png").write_bytes(b"\x89PNG\r\n")
    (tmp_path / "press-ignored").write_text("")
    (tmp_path / "fail-set").write_text("")
    watch_events(tmp_path, watch, ["goingToScreenSaver 4"])
    assert log_lines(tmp_path) == ["power event: goingToScreenSaver 4",
                                   "power: pressed the power button (exit 1), state=screenSaver"]
    assert lines(tmp_path / "eips") == []


def test_power_watch_presses_and_logs_once_per_row_of_readyToSuspend(tmp_path, watch):
    # powerd repeats readyToSuspend every few seconds until it suspends
    (tmp_path / "press-ignored").write_text("")
    watch_events(tmp_path, watch, ["readyToSuspend 10", "readyToSuspend 8", "battLevelChanged 99",
                                   "readyToSuspend 7"], state="readyToSuspend")
    assert log_lines(tmp_path) == ["power event: readyToSuspend 10",
                                   "power: pressed the power button (exit 0), state=readyToSuspend"]
    assert calls(tmp_path) == [PRESS]           # no RTC wakeup: a one-off one did not wake a PW4


def test_power_watch_logs_readyToSuspend_again_after_another_event(tmp_path, watch):
    watch_events(tmp_path, watch, ["readyToSuspend 10", "outOfScreenSaver 1", "readyToSuspend 9"],
                 state="active")
    assert log_lines(tmp_path) == ["power event: readyToSuspend 10",
                                   "power event: outOfScreenSaver 1",
                                   "power event: readyToSuspend 9"]


def test_power_watch_brings_the_kindle_back_after_waking_up(tmp_path, watch):
    # a Kindle woken some other way than the button wakes into the screen saver (powerd quotes
    # the kind of suspend, as seen on a PW4)
    watch_events(tmp_path, watch, ['suspending "mem"', "wakeupFromSuspend 61"])
    assert log_lines(tmp_path) == ["power event: suspending mem",
                                   "power event: wakeupFromSuspend 61", PRESSED]
    assert calls(tmp_path) == [PRESS]


def test_power_watch_skips_battery_timer_and_unknown_events(tmp_path, watch):
    watch_events(tmp_path, watch, ["battLevelChanged 98", 'battStateInfoChanged {"battInfo":[]}',
                                   "t1TimerReset", "exitingScreenSaver", "resuming", "charging",
                                   "usbConfigured", "other 5", ""])
    assert log_lines(tmp_path) == []
    assert calls(tmp_path) == []


def test_power_watch_logs_only_letters_and_digits(tmp_path, watch):
    watch_events(tmp_path, watch, ["goingToScreenSaver 2;reboot", "suspending"], state="active")
    assert log_lines(tmp_path) == ["power event: goingToScreenSaver 2reboot",
                                   "power event: suspending"]


def test_power_watch_stops_with_its_loop(tmp_path, watch):
    watch_events(tmp_path, watch, ["goingToScreenSaver 2"], loop=dead_pid())
    assert log_lines(tmp_path) == []
    assert calls(tmp_path) == []


def wait_for(condition, seconds=5):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def test_power_watch_start_runs_one_watcher_per_loop(tmp_path, watch):
    (tmp_path / "inkdoor.lock").mkdir()
    (tmp_path / "block").write_text("")
    shell = run(tmp_path, "keep_awake; power_watch_start; keep_awake; echo $$", path_dirs=[watch])
    wait_for(lambda: lines(tmp_path / "waits"))
    time.sleep(0.3)
    assert len(lines(tmp_path / "waits")) == 1
    assert lines(tmp_path / "waits") == ["-m -s 0 com.lab126.powerd *"]
    assert lines(tmp_path / "inkdoor.lock" / "watch")[0].split()[1] == shell


def test_power_watch_start_restarts_a_watcher_that_stopped(tmp_path, watch):
    (tmp_path / "inkdoor.lock").mkdir()                 # lipc-wait-event ends at once here
    run(tmp_path, 'power_watch_start; read -r pid owner < "$WATCH"; '
                  'while kill -0 "$pid" 2>/dev/null; do sleep 0.05; done; power_watch_start',
        path_dirs=[watch])
    wait_for(lambda: len(lines(tmp_path / "waits")) == 2)


def test_power_watch_start_replaces_the_watcher_of_a_loop_that_died(tmp_path, watch):
    (tmp_path / "inkdoor.lock").mkdir()
    old = subprocess.Popen([shutil.which("sleep"), "30"])
    (tmp_path / "inkdoor.lock" / "watch").write_text(f"{old.pid} {dead_pid()}\n")
    shell = run(tmp_path, "power_watch_start; echo $$", path_dirs=[watch])
    assert old.wait(timeout=5) is not None
    wait_for(lambda: lines(tmp_path / "waits"))
    watcher, owner = lines(tmp_path / "inkdoor.lock" / "watch")[0].split()
    assert owner == shell and watcher != str(old.pid)


def test_power_watch_start_only_runs_under_the_display(tmp_path, watch):
    assert run(tmp_path, "power_watch_start && echo ok", path_dirs=[watch]) == "ok"   # no lock
    assert not (tmp_path / "waits").exists()


def test_power_watch_start_without_lipc_wait_event_does_nothing(tmp_path, powerd):
    (tmp_path / "inkdoor.lock").mkdir()
    assert run(tmp_path, "power_watch_start && echo ok", path_dirs=[powerd]) == "ok"
    assert not (tmp_path / "inkdoor.lock" / "watch").exists()


def test_power_watch_only_appends_to_the_log(tmp_path, watch):
    # trimming stays with the loop's log(), so the two processes never rewrite the file together
    log = tmp_path / "inkdoor" / "log.txt"
    log.parent.mkdir(exist_ok=True)
    log.write_text("2026-01-01 00:00:00 old line\n" * 4000)       # over log()'s 100 KB
    watch_events(tmp_path, watch, ["suspending mem"], state="active")
    assert len(lines(log)) == 4001
    assert log_lines(tmp_path)[-1] == "power event: suspending mem"


# --- the hardware watchdog: watchdog_start, watchdog_feed, watchdog_beat ------------------------

# Returns at once. During each of the first tmp_path/passes calls the loop finishes a pass, and a
# call made while holding the watchdog device (descriptor 3) is recorded in tmp_path/fd3.
FAKE_SLEEP = """#!/bin/sh
echo "$*" >> "{root}/sleeps"
if (true >&3) 2>/dev/null; then echo "$*" >> "{root}/fd3"; fi
n=$(wc -l < "{root}/sleeps")
[ "$n" -le "$(cat "{root}/passes" 2>/dev/null || echo 0)" ] && echo "$n" > "{root}/inkdoor.lock/beat"
exit 0
"""
STOPPED = "watchdog: the display stopped, letting the Kindle restart"
# an interval so long that a feeder spinning over the instant sleep never reaches its stall limit
STILL = 1000000


@pytest.fixture
def dog(tmp_path, powerd):
    """powerd plus a stand-in sleep and sync, under the display's lock."""
    for name, body in (("sleep", FAKE_SLEEP), ("sync", FAKE_SYNC)):
        (powerd / name).write_text(body.format(root=tmp_path))
        (powerd / name).chmod(0o755)
    (tmp_path / "inkdoor.lock").mkdir()
    return powerd


def dog_lines(tmp_path):
    return [line for line in log_lines(tmp_path) if line.startswith("watchdog:")]


def test_watchdog_feeds_while_the_loop_finishes_passes(tmp_path, dog):
    (tmp_path / "passes").write_text("3\n")
    run(tmp_path, "WATCHDOG_STALL=30; (watchdog_feed $$)", path_dirs=[dog])
    device = tmp_path / "watchdog0"
    # fed until more than 30 s went by without a pass (time counts in feeds of 10 s); never a "V",
    # which would let the kernel turn it off
    assert device.read_text() == "x" * 7
    assert lines(tmp_path / "sleeps") == ["10"] * 7
    assert log_lines(tmp_path) == [
        f"watchdog: on ({device})",
        "watchdog: no pass of the display for 40s, letting the Kindle restart"]
    assert [int(n) for n in lines(tmp_path / "syncs")] == [1, 2]   # each line reaches storage
    assert not (tmp_path / "fd3").exists()      # a leftover sleep never holds the device


def test_watchdog_waits_the_interval_plus_five_minutes_for_a_pass(tmp_path, dog):
    run(tmp_path, "(watchdog_feed $$)", interval=60, path_dirs=[dog])
    # the longest wait between two downloads, plus 5 minutes for Wi-Fi and the download
    assert len(lines(tmp_path / "sleeps")) == 36
    assert dog_lines(tmp_path)[-1] == (
        "watchdog: no pass of the display for 370s, letting the Kindle restart")


def test_watchdog_lets_the_kindle_restart_when_the_loop_is_gone(tmp_path, dog):
    run(tmp_path, f"(watchdog_feed {dead_pid()})", path_dirs=[dog])
    device = tmp_path / "watchdog0"
    assert device.read_text() == ""             # opened (which arms it), never fed, no "V"
    assert log_lines(tmp_path) == [f"watchdog: on ({device})", STOPPED]


def test_watchdog_beat_counts_the_passes(tmp_path):
    (tmp_path / "inkdoor.lock").mkdir()
    assert run(tmp_path, 'watchdog_beat; watchdog_beat; cat "$BEAT"') == "2"


def test_watchdog_beat_without_the_lock_does_nothing(tmp_path):
    assert run(tmp_path, "watchdog_beat && echo ok") == "ok"
    assert not (tmp_path / "inkdoor.lock").exists()


def test_watchdog_start_feeds_one_watchdog_per_loop(tmp_path, dog):
    # keep_awake starts it again on every pass, so it must not start a second feeder
    shell = run(tmp_path, "watchdog_start; watchdog_start; keep_awake; echo $$", interval=STILL,
                path_dirs=[dog], watchdog="/dev/null")
    wait_for(lambda: STOPPED in log_lines(tmp_path))
    assert dog_lines(tmp_path) == ["watchdog: on (/dev/null)", STOPPED]
    assert lines(tmp_path / "inkdoor.lock" / "watchdog")[0].split()[1] == shell


def test_keep_awake_starts_the_watchdog(tmp_path, dog):
    run(tmp_path, "keep_awake", interval=STILL, path_dirs=[dog], watchdog="/dev/null")
    wait_for(lambda: STOPPED in log_lines(tmp_path))
    assert dog_lines(tmp_path) == ["watchdog: on (/dev/null)", STOPPED]


def test_watchdog_start_replaces_the_feeder_of_a_loop_that_died(tmp_path, dog):
    old = subprocess.Popen([shutil.which("sleep"), "30"])
    (tmp_path / "inkdoor.lock" / "watchdog").write_text(f"{old.pid} {dead_pid()}\n")
    shell = run(tmp_path, "watchdog_start; echo $$", interval=STILL, path_dirs=[dog],
                watchdog="/dev/null")
    assert old.wait(timeout=5) is not None      # the device takes one holder at a time
    feeder, owner = lines(tmp_path / "inkdoor.lock" / "watchdog")[0].split()
    assert owner == shell and feeder != str(old.pid)
    wait_for(lambda: STOPPED in log_lines(tmp_path))
    assert dog_lines(tmp_path) == ["watchdog: on (/dev/null)", STOPPED]


def test_watchdog_start_only_runs_under_the_display(tmp_path, dog):
    (tmp_path / "inkdoor.lock").rmdir()
    assert run(tmp_path, "watchdog_start && echo ok", path_dirs=[dog], watchdog="/dev/null") == "ok"
    time.sleep(0.3)
    assert dog_lines(tmp_path) == []


@pytest.mark.parametrize("kind", ["missing", "plain file"])
def test_watchdog_start_needs_a_device(tmp_path, dog, kind):
    device = tmp_path / "watchdog0"
    if kind == "plain file":
        device.write_text("")
    assert run(tmp_path, "watchdog_start && echo ok", path_dirs=[dog]) == "ok"
    assert not (tmp_path / "inkdoor.lock" / "watchdog").exists()
    # a missing node is never created (a Paperwhite 4 has no /dev/watchdog), a plain file never
    # written
    if kind == "plain file":
        assert device.read_text() == ""
    else:
        assert not device.exists()


# --- the display after a restart: autostart, autostart_install ----------------------------------

# a sleep that takes a moment, so a stand-in lipc-wait-event running beside it gets its turn
SLOW_SLEEP = """#!/bin/sh
echo "$*" >> "{root}/sleeps"
# on the call named in tmp_path/start-at, the display starts (tmp_path/loop-pid holds its PID)
if [ "$(wc -l < "{root}/sleeps")" -eq "$(cat "{root}/start-at" 2>/dev/null || echo 0)" ]; then
  mkdir -p "{root}/inkdoor.lock" && cp "{root}/loop-pid" "{root}/inkdoor.lock/pid"
fi
exec "{sleep}" 0.05
"""
FAKE_LOOP = """#!/bin/sh
echo "$$ $*" >> "{root}/started"
"""
FAKE_MNTROOT = """#!/bin/sh
echo "$*" >> "{root}/mntroot"
case "$1" in
  rw) chmod u+w "{root}/etc/upstart" ;;
  ro) chmod u-w "{root}/etc/upstart" ;;
esac
"""
WAITING = ("autostart: the display was on before the restart; it starts in 120s unless the power "
           "button is pressed")
STARTING = "autostart: starting the display"
# as root, a folder without write permission is still writable, so it cannot stand for the
# read-only system partition
not_root = pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0,
                              reason="root can write to a read-only folder")


@pytest.fixture
def boot(tmp_path, powerd):
    """A Kindle just restarted with the display on: powerd, lipc-wait-event, eips and a stand-in
    loop.sh that records each start in tmp_path/started."""
    for name, body in (("lipc-wait-event", LIPC_WAIT), ("eips", FAKE_EIPS),
                       ("sleep", SLOW_SLEEP)):
        (powerd / name).write_text(body.format(root=tmp_path, sleep=shutil.which("sleep")))
        (powerd / name).chmod(0o755)
    home = tmp_path / "inkdoor"
    home.mkdir()
    (home / "loop.sh").write_text(FAKE_LOOP.format(root=tmp_path))
    (home / "display-on").write_text("")
    return powerd


def started(tmp_path):
    wait_for(lambda: lines(tmp_path / "started"))
    time.sleep(0.2)
    return lines(tmp_path / "started")


def test_autostart_starts_the_display_after_the_wait(tmp_path, boot):
    run(tmp_path, "autostart", path_dirs=[boot])
    assert len(started(tmp_path)) == 1
    # 120 s in steps of 5, counted rather than read from the clock
    assert lines(tmp_path / "sleeps") == ["5"] * 24
    assert log_lines(tmp_path) == [WAITING, STARTING]
    assert lines(tmp_path / "waits") == ["-s 120 com.lab126.powerd goingToScreenSaver"]
    assert (tmp_path / "inkdoor" / "display-on").exists()       # the next restart does it again


@pytest.mark.parametrize("language, first, second", [
    ("en-US", "inkdoor shows the door in 90 s ", "press the power button to keep the Kindle"),
    ("pt-BR", "o inkdoor mostra a porta em 90 s ", "aperte o botao liga/desliga para usar o Kindle"),
])
def test_autostart_says_how_to_keep_the_kindle(tmp_path, boot, language, first, second):
    run(tmp_path, "autostart", path_dirs=[boot], language=language)
    notes = lines(tmp_path / "eips")
    # from 30 s on, once the home screen is up, and again every 15 s in case it was drawn over
    assert notes[:2] == [f"1 1 {first}", f"1 2 {second}"]
    assert [note.split(" s ")[0].rsplit(" ", 1)[1] for note in notes[::2]] == [
        "90", "75", "60", "45", "30", "15"]


def test_autostart_keeps_the_kindle_after_a_press_of_the_power_button(tmp_path, boot):
    (tmp_path / "events").write_text("goingToScreenSaver 2\n")
    run(tmp_path, "autostart", path_dirs=[boot])
    time.sleep(0.3)
    assert not (tmp_path / "started").exists()
    assert len(lines(tmp_path / "sleeps")) < 24
    assert log_lines(tmp_path) == [
        WAITING, "autostart: the power button was pressed (state=active), the normal Kindle stays"]
    assert not (tmp_path / "inkdoor" / "display-on").exists()   # later restarts keep it too


@pytest.mark.parametrize("state", ["screenSaver", "readyToSuspend", "suspended"])
def test_autostart_keeps_the_kindle_when_powerd_went_to_sleep(tmp_path, boot, state):
    (boot / "lipc-wait-event").unlink()
    (tmp_path / "powerd" / "state").write_text(f"{state}\n")
    run(tmp_path, "autostart", path_dirs=[boot])
    time.sleep(0.3)
    assert not (tmp_path / "started").exists()
    assert log_lines(tmp_path)[-1] == (
        f"autostart: the power button was pressed (state={state}), the normal Kindle stays")
    assert not (tmp_path / "inkdoor" / "display-on").exists()


@pytest.mark.parametrize("event, state", [
    ("", None),                     # a state that cannot be read is no press
    ("timeout\n", "active"),
    ("outOfScreenSaver 1\n", "active"),
    ("", "booting"),                # nor is a state that is not a sleep state
])
def test_autostart_starts_without_a_press(tmp_path, boot, event, state):
    (tmp_path / "events").write_text(event)
    if state is None:
        (tmp_path / "powerd" / "state").unlink()
    else:
        (tmp_path / "powerd" / "state").write_text(f"{state}\n")
    run(tmp_path, "autostart", path_dirs=[boot])
    assert len(started(tmp_path)) == 1
    assert log_lines(tmp_path)[-1] == STARTING


def test_autostart_steps_aside_when_the_display_is_started_during_the_wait(tmp_path, boot):
    loop = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                             str(tmp_path / "inkdoor" / "loop.sh")])
    try:
        (tmp_path / "loop-pid").write_text(f"{loop.pid}\n")
        (tmp_path / "start-at").write_text("7\n")            # tapped 35 s after the job started
        run(tmp_path, "autostart", path_dirs=[boot])
        time.sleep(0.3)
        assert len(lines(tmp_path / "sleeps")) == 7
        assert lines(tmp_path / "eips") == [               # one note, never drawn over the door
            "1 1 inkdoor shows the door in 90 s ", "1 2 press the power button to keep the Kindle"]
        assert not (tmp_path / "started").exists() and log_lines(tmp_path) == [WAITING]
    finally:
        loop.kill()
        loop.wait()


def test_autostart_does_nothing_when_the_display_was_off(tmp_path, boot):
    (tmp_path / "inkdoor" / "display-on").unlink()
    assert run(tmp_path, "autostart && echo ok", path_dirs=[boot]) == "ok"
    assert log_lines(tmp_path) == [] and not (tmp_path / "inkdoor.autostart").exists()


def test_autostart_acts_once_per_boot(tmp_path, boot):
    (tmp_path / "inkdoor.autostart").mkdir()
    assert run(tmp_path, "autostart && echo ok", path_dirs=[boot]) == "ok"
    assert log_lines(tmp_path) == [] and not (tmp_path / "sleeps").exists()


def test_start_display_starts_the_loop_once(tmp_path, boot):
    run(tmp_path, "start_display", path_dirs=[boot])
    assert len(started(tmp_path)) == 1
    loop = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                             str(tmp_path / "inkdoor" / "loop.sh")])
    try:
        (tmp_path / "inkdoor.lock").mkdir()
        (tmp_path / "inkdoor.lock" / "pid").write_text(f"{loop.pid}\n")
        run(tmp_path, "start_display", path_dirs=[boot])
        time.sleep(0.3)
        assert len(lines(tmp_path / "started")) == 1
    finally:
        loop.kill()
        loop.wait()


@pytest.fixture
def upstart(tmp_path, powerd):
    """A stand-in /etc/upstart in tmp_path, and a mntroot that makes it writable or read-only."""
    (tmp_path / "etc" / "upstart").mkdir(parents=True)
    (powerd / "mntroot").write_text(FAKE_MNTROOT.format(root=tmp_path))
    (powerd / "mntroot").chmod(0o755)
    yield powerd
    (tmp_path / "etc" / "upstart").chmod(0o755)


def job(tmp_path):
    return tmp_path / "etc" / "upstart" / "inkdoor.conf"


def test_autostart_install_puts_the_job_in_upstart(tmp_path, upstart):
    run(tmp_path, "autostart_install; autostart_install", path_dirs=[upstart])
    text = job(tmp_path).read_text()
    assert "\nstart on started lab126_gui\ntask\nscript\n" in text
    assert f"/bin/sh {tmp_path}/inkdoor/autostart.sh >/dev/null" in text
    assert text == run(tmp_path, "autostart_job") + "\n"
    assert log_lines(tmp_path) == [f"autostart: installed {job(tmp_path)}"]   # once
    assert not (tmp_path / "mntroot").exists()          # the folder was writable already


@not_root
def test_autostart_install_makes_the_system_partition_writable_for_the_copy(tmp_path, upstart):
    (tmp_path / "etc" / "upstart").chmod(0o555)
    run(tmp_path, "autostart_install", path_dirs=[upstart])
    assert job(tmp_path).is_file()
    assert lines(tmp_path / "mntroot") == ["rw", "ro"]
    assert not os.access(tmp_path / "etc" / "upstart", os.W_OK)    # read-only again


def test_autostart_install_replaces_an_older_job(tmp_path, upstart):
    job(tmp_path).write_text("start on started lab126_gui\nexec true\n")
    run(tmp_path, "autostart_install", path_dirs=[upstart])
    assert job(tmp_path).read_text() == run(tmp_path, "autostart_job") + "\n"


@not_root
def test_autostart_install_logs_a_job_it_could_not_install(tmp_path, upstart):
    (upstart / "mntroot").unlink()
    (tmp_path / "etc" / "upstart").chmod(0o555)
    assert run(tmp_path, "autostart_install && echo ok", path_dirs=[upstart]) == "ok"
    assert not job(tmp_path).exists() and list((tmp_path / "etc" / "upstart").iterdir()) == []
    assert log_lines(tmp_path) == [
        f"autostart: could not install {job(tmp_path)}, the display will not start after a restart"]


def test_autostart_install_without_upstart_does_nothing(tmp_path, powerd):
    assert run(tmp_path, "autostart_install && echo ok", path_dirs=[powerd]) == "ok"
    assert log_lines(tmp_path) == []


def test_the_job_starts_autostart_in_the_background(tmp_path):
    text = run(tmp_path, "autostart_job")
    body = text[text.index("\nscript\n") + 8:text.index("\nend script")]
    home = tmp_path / "inkdoor"
    # upstart runs the script with sh -e; the boot must not wait for autostart.sh
    assert subprocess.run(["sh", "-e", "-c", body], timeout=5).returncode == 0   # not there yet
    (home / "autostart.sh").write_text(f'sleep 3; echo ran > "{tmp_path}/ran"\n')
    began = time.monotonic()
    subprocess.run(["sh", "-e", "-c", body], timeout=5, check=True)
    assert time.monotonic() - began < 2.5
    wait_for(lambda: (tmp_path / "ran").exists(), seconds=10)


def test_the_loop_turns_on_the_autostart_when_it_starts():
    with open(os.path.join(FOLDER, "loop.sh")) as f:
        lines = [line.strip() for line in f]
    position = {name: next(i for i, line in enumerate(lines) if line.startswith(name))
                for name in ("take_lock", 'touch "$DISPLAY_ON"', "autostart_install",
                             "stop lab126_gui")}
    assert (position["take_lock"] < position['touch "$DISPLAY_ON"'] <
            position["autostart_install"] < position["stop lab126_gui"])


def test_the_boot_script_and_the_scriptlet_share_start_display():
    with open(os.path.join(FOLDER, "autostart.sh")) as f:
        boot = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    assert boot[-2:] == [". /mnt/us/inkdoor/common.sh", "autostart"]
    with open(os.path.join(FOLDER, "..", "documents", "inkdoor-start.sh")) as f:
        assert "\nstart_display" in f.read()
