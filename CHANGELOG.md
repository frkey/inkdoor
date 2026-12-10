# Changelog

All notable changes to inkdoor are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

The Kindle scripts have their own version, which KPM uses to offer updates (`;kpm upgrade`).
It is shown next to each release.

## [Unreleased]

### Added

- After a restart, the Kindle shows the door again by itself when the display was on before: it
  keeps its home screen for about two minutes, with a note, and then starts the display. Pressing
  the power button during those two minutes keeps the normal Kindle, after later restarts too. The
  display installs a small startup job in the Kindle's system for this, which uninstalling
  inkdoor removes. Needs the Kindle scripts 1.3.4.
  ([#153](https://github.com/frkey/inkdoor/issues/153))

## [1.3.8] - 2026-12-09

A Kindle fix: a Kindle that hangs under the display restarts by itself through its hardware
watchdog. Nothing changes in `config.toml`. Kindle scripts: 1.3.3 (`;kpm update`, then
`;kpm upgrade`).

### Fixed

- A Kindle that hangs under the display now restarts by itself through its hardware watchdog
  (about 2 minutes later on a Paperwhite 4), instead of keeping an old status on the door until
  someone restarts it. A display stuck for five minutes beyond its update interval restarts the
  Kindle too. After the restart, start the display again. Needs the Kindle scripts 1.3.3.
  ([#162](https://github.com/frkey/inkdoor/issues/162))

## [1.3.7] - 2026-12-04

A Kindle fix: the display logs the Kindle's sleep events as they happen and brings it back out of
the screen saver. Nothing changes in `config.toml`. Kindle scripts: 1.3.2 (`;kpm update`, then
`;kpm upgrade`).

### Fixed

- A Kindle that starts to fall asleep under the display is woken back up on its own, instead of
  freezing the door on an old status until a restart. `inkdoor/log.txt` also records each sleep
  event the moment it happens (and why: the power button, the idle timer or a magnetic cover), so a
  door that still freezes shows whether the Kindle went to sleep or stopped. Needs the Kindle
  scripts 1.3.2. ([#158](https://github.com/frkey/inkdoor/issues/158))

## [1.3.6] - 2026-11-23

A Kindle fix: the display keeps the Kindle awake and logs its power state. Nothing changes
in `config.toml`. Kindle scripts: 1.3.1 (`;kpm update`, then `;kpm upgrade`).

### Fixed

- The Kindle no longer falls asleep when another part of its system turns its "stay awake"
  setting back off (its font updater does), which froze the door on an old status with the light
  off until a restart. The display now checks the setting on every update, and `inkdoor/log.txt`
  records the Kindle's power state (sleep state, battery, charging) when it changes and once an
  hour, so a door that froze shows when it stopped and whether it was charging. Needs the Kindle
  scripts 1.3.1. ([#152](https://github.com/frkey/inkdoor/issues/152))

## [1.3.5] - 2026-11-19

A small release: a multi-day event no longer slows down reading the rest of its calendar.
Nothing changes in `config.toml` or on the Kindle. Kindle scripts: 1.3.0 (unchanged).

### Fixed

- A multi-day event (a trip, a conference, time off) no longer slows down reading the rest of its
  calendar. While one was under way, a large calendar could take over 30 seconds to read and turn
  the door to "Knock first"; it now reads in about the same time as on any other day.
  ([#145](https://github.com/frkey/inkdoor/issues/145))

## [1.3.4] - 2026-11-19

A small release: Outlook calendars that name their time zones the Windows way read within the
time limit again. Nothing changes in `config.toml` or on the Kindle. Kindle scripts: 1.3.0
(unchanged).

### Fixed

- Outlook calendars that name their time zones the Windows way ("Mountain Standard Time") read
  in a couple of seconds again, instead of timing out and turning the door to "Knock first". Those
  names now follow the IANA time zone rules, as before icalendar 7.3, so an outdated time zone
  definition in the calendar no longer shifts its events by an hour.
  ([#144](https://github.com/frkey/inkdoor/issues/144))

## [1.3.3] - 2026-11-13

A small release: servers stop trusting the previous release signing key, and releases are signed
with the new one. Servers still on 1.3.1 or older must update to 1.3.2 first. Nothing changes in
`config.toml` or on the Kindle. Kindle scripts: 1.3.0 (unchanged).

### Security

- `deploy/install.sh` no longer trusts the previous release signing key; releases are signed with
  the key added in 1.3.2. Servers still on 1.3.1 or older must update to 1.3.2 first (or use
  `--ref`). ([#137](https://github.com/frkey/inkdoor/issues/137))

## [1.3.2] - 2026-11-13

A small release: servers now also trust a second release signing key, so the release key can be
replaced. Nothing changes in `config.toml` or on the Kindle. Kindle scripts: 1.3.0 (unchanged).

### Security

- `deploy/install.sh` now also trusts a second release signing key, so a later release can be
  signed with it. Releases signed with the current key keep installing.
  ([#137](https://github.com/frkey/inkdoor/issues/137))

## [1.3.1] - 2026-11-12

A small release: a restart no longer makes the door forget the day's calendars. Nothing changes
in `config.toml` or on the Kindle. Kindle scripts: 1.3.0 (unchanged).

### Changed

- `inkdoor serve` keeps today's last good read of each calendar in a private file next to the
  image (`sources-cache.json`), so a restart or an update while a calendar cannot be read no
  longer turns the door to "Knock first". ([#131](https://github.com/frkey/inkdoor/issues/131))

## [1.3.0] - 2026-11-12

A feature release: a redesigned web admin, with Home as a dashboard of the door. Nothing changes
in `config.toml` or on the Kindle. Kindle scripts: 1.3.0 (unchanged).

### Changed

- Admin: a new look (ink on paper), with what the door says shown on every page. "Log out" is
  now only in the top bar.
- Admin: the Screen page is grouped into cards, shows the door beside the form, and workday and
  night light times use the same control (the light in half hours; a time set by hand in
  `config.toml` is kept).
- Admin: Calendars is one list with a row per calendar, and Tasks is one card. Removing a
  calendar now happens on its edit page.
- Admin: Home is now a dashboard: what the door says and when it changes next, today's
  timeline, each source's state in plain words, and when the Kindle last fetched the image.

## [1.2.0] - 2026-11-12

A feature release: an optional night schedule for the Kindle's light. Kindle scripts: 1.3.0
(update them with `;kpm update`, then `;kpm upgrade`, to use the night light).

### Added

- An optional schedule turns the Kindle's frontlight off at night and brings it back to its
  previous level in the morning (Screen page, or `light_off`/`light_on` in `[display]`). Needs the
  Kindle scripts 1.3.0.

### Fixed

- A whole-hour setting out of range in `config.toml` (for example `workday_end = 25`) is explained
  again: `inkdoor check` and the admin's pages crashed while describing it, and `inkdoor serve`
  logged only an error type.
- Screen readers read the help text under the workday hours and the Kindle light fields on the
  admin's Screen page.

## [1.1.2] - 2026-11-10

A bug-fix release. Kindle scripts: 1.2.0 (unchanged).

### Fixed

- The dashed line after a free gap in today's list ("free · 1h") no longer runs a few pixels past
  the right margin.

## [1.1.1] - 2026-11-10

A security and bug-fix release. Kindle scripts: 1.2.0 (unchanged).

### Fixed

- `config.example.toml` no longer sets `status_label = "Busy"` on the Personal calendar, which
  showed **BUSY** in English on doors in other languages. A config started from it (by hand, or by
  the first installer) keeps the label: if your door shows a word in the wrong language, clear
  **Door word** for that calendar in the admin to get the translated default.

### Security

- Installs and updates with `deploy/install.sh` get Pillow 13.0.0, setuptools 84.2.1 and certifi
  2026.10.23, which fix known vulnerabilities. Pillow 13 needs Python 3.11, so servers on Python
  3.10 (Ubuntu 22.04) keep Pillow 12.3.0 for now.

## [1.1.0] - 2026-10-16

A security release. Kindle scripts: 1.2.0 (unchanged).

### Security

- The admin and the Kindle image no longer accept names ending in `.fritz.box` or `.ts.net`
  without being listed: both are public domains. If the Kindle's `URL` or your browser uses such
  a name, add it to `[admin] allowed_hosts` (see the server guide).
- Calendars and task lists are read in a separate process with a 30-second limit and at most
  20,000 occurrences in the window read. A calendar that goes past either counts as unreadable
  (the door falls back on today's data or **Knock first**) instead of stalling the server.
- If the server stops finishing refreshes (more than 15 minutes late) or the image on disk is
  from before a long outage, the Kindle gets an error screen instead of a status that may be old.
- `install.sh` installs the latest release instead of `master`, also when updating an install
  that was on `master` by default (pass `--ref master` to stay on it). The Proxmox script does
  the same.
- `install.sh` installs the Python packages at exact versions checked against their hashes
  (`deploy/requirements.txt`), and builds inkdoor without fetching anything unpinned.
- Releases are signed, and `install.sh` installs a release only when its tag carries the inkdoor
  release signature; otherwise it stops without changing anything.
- CI runs with a read-only token, pins its actions by commit and audits the pinned packages for
  known vulnerabilities every week; Dependabot proposes updates.

### Changed

- `inkdoor check` and **Test link** list the next events in order of start.

## [1.0.0] - 2026-10-15

The first public release. Kindle scripts: 1.2.0.

### The door

- A 16-gray screen that someone at the door can read from 2 meters away: **In a meeting**
  (or the calendar's own label) until when, and what comes next; **Free** until the next
  meeting; after hours; and **Knock first** whenever inkdoor cannot be sure.
- Today's agenda with free gaps, a "now" marker and finished events folded away; all-day events
  as tags; after the workday, tomorrow's agenda.
- Tasks due today and overdue ones from a TickTick subscription link, with priorities.
- A footer with tomorrow at a glance and a legend of the calendars, told apart by pattern
  (solid, striped, outline) since e-ink has no color.
- The door never says "Free" without knowing: a busy calendar that cannot be read keeps its last
  good data for the day, and with none the door says "Knock first". If drawing fails, an error
  screen replaces the old image.
- Every Kindle screen that current jailbreaks support, from 600 × 800 to the Scribe's
  1860 × 2480, drawn at the device's resolution with text sized for it.
- Status changes reach the door within seconds: the server redraws when a meeting starts or
  ends and tells the Kindle when to come back.

### Calendars

- Any number of ICS links: Outlook, Google, a Nextcloud or Radicale server on your network, or
  any other. Calendars are never merged; repeats inside one calendar are.
- Recurring events, their exceptions and time zones. A calendar published with "busy" detail
  only still drives the door.
- Per calendar: marks you busy or is only listed, its pattern, and its own status word.
- Links are fetched with a size cap, a deadline and a redirect limit, never to the server's own
  loopback or link-local addresses, and are never shown in full again, logged or printed.
- `inkdoor check` and the admin's **Test link** explain what is wrong with a link in plain words.

### Web admin

- Served on the same port as the Kindle image (3667), behind a login: scrypt password, sessions
  in memory, login rate limit, CSRF protection and a Host allowlist against DNS rebinding.
- **Home** with the door's status, a live preview, "Update now" and the Kindle files;
  **Calendars** and **Tasks** to add, test, edit, reorder and remove links; **Screen** for the
  Kindle model, language, time zone, clock, workday and refresh; **Account** for the password.
- Step-by-step help where people get stuck: where to find each calendar's link, how to install
  on the Kindle.
- Edits `config.toml` in place, atomically and privately, keeps a backup, and can restore it.

### Kindle

- Scriptlets to test the connection and start the display, written for BusyBox `sh`.
- **Download the Kindle files** in the admin: a zip with this server's address and language
  already set.
- The server is a KPM repository: open **inkdoor - connect KPM** once, and later updates are
  `;kpm update` and `;kpm upgrade` in the search bar.

### Server

- `deploy/install.sh` installs or updates inkdoor as a sandboxed systemd service on
  Debian/Ubuntu, and announces it as `<hostname>.local` on the network.
- `deploy/proxmox/create-lxc.sh` creates an unprivileged LXC container on Proxmox VE and installs
  inkdoor in it with one command.
- Keeps serving with a broken or missing config, showing the setup or error screen; with a
  broken file the admin stays reachable to restore the last good version.

### Languages

- English (US) and Brazilian Portuguese, with each language's clock and dates, in the door, the
  admin, the command line, the Kindle messages, the installers and the docs.

[Unreleased]: https://github.com/frkey/inkdoor/compare/v1.3.8...HEAD
[1.3.8]: https://github.com/frkey/inkdoor/releases/tag/v1.3.8
[1.3.7]: https://github.com/frkey/inkdoor/releases/tag/v1.3.7
[1.3.6]: https://github.com/frkey/inkdoor/releases/tag/v1.3.6
[1.3.5]: https://github.com/frkey/inkdoor/releases/tag/v1.3.5
[1.3.4]: https://github.com/frkey/inkdoor/releases/tag/v1.3.4
[1.3.3]: https://github.com/frkey/inkdoor/releases/tag/v1.3.3
[1.3.2]: https://github.com/frkey/inkdoor/releases/tag/v1.3.2
[1.3.1]: https://github.com/frkey/inkdoor/releases/tag/v1.3.1
[1.3.0]: https://github.com/frkey/inkdoor/releases/tag/v1.3.0
[1.2.0]: https://github.com/frkey/inkdoor/releases/tag/v1.2.0
[1.1.2]: https://github.com/frkey/inkdoor/releases/tag/v1.1.2
[1.1.1]: https://github.com/frkey/inkdoor/releases/tag/v1.1.1
[1.1.0]: https://github.com/frkey/inkdoor/releases/tag/v1.1.0
[1.0.0]: https://github.com/frkey/inkdoor/releases/tag/v1.0.0
