# Bedtime Guardian

A small, separate Windows project that by default gives you a **9:55 PM
warning** and then **automatically shuts down the laptop at 10:00 PM**, every
day, using local time. You can change either time in one step. The chess
project is untouched.

The interactive fidget preview, with the enlarged sheep centred in the open sky
between the warning message and the “Fidget as long as you like” line, aligned
horizontally with its “F”:

![Bedtime Guardian preview with the enlarged sheep hopping from the F](screenshots/preview_sheep.png)

At the top of the leap, still balanced in the middle of the card:

![Sheep leaping over the fence above the footer text](screenshots/preview_sheep_jump.png)

The real 9:55 PM warning (the sheep uses the compact gap so the countdown stays readable):

![Bedtime warning card with the pointer glow following the mouse](screenshots/bedtime_warning.png)

Clicking the dot field sends out a ripple:

![Bedtime warning card after a click ripple](screenshots/bedtime_warning_ripple.png)

## How it runs

The installer registers a per-user Windows task named **Bedtime Guardian**.
It starts automatically whenever that Windows user signs in, needs no
administrator password, and uses only the Python standard library for
scheduling. The animated fidget card uses Pillow, which the installer installs
automatically if needed. See [INSTALL.md](INSTALL.md) for the short setup
guide.

| Default local time | What happens |
| --- | --- |
| **9:55 PM** | An always-on-top gradient fidget card appears in the bottom-right corner of the main screen, with a live countdown, a **Shut down now** button, and a **Hide** button. A small crescent moon and a softly twinkling star field sit in the dark violet sky. Violet-to-icy-blue light follows the pointer across a dense field of tiny decorative buttons, and clicking the field makes a ripple. A native Windows toast notification is posted as well, and the card plays the Windows alert sound. |
| **10:00 PM** | Bedtime Guardian runs Windows' `shutdown.exe /s /f /t 0`. Windows shuts down immediately and force-closes apps. This is why the warning says **Save your work now**. |
| Rest of the day | It sleeps quietly, using at most a 30-second clock check. The next local calendar day starts with a clean warning/shutdown state. |

The on-screen card is deliberate: Windows notifications can be silenced by
Focus Assist / Do Not Disturb, while the topmost card still appears over other
apps. The native toast is kept in Notification Center as a second reminder.

## The fidget card

- **Dark cool aurora gradient:** midnight violet, deep purple, indigo and
  shadowy icy blue blend with subdued blooms and fine grain. The darker canvas
  makes the pointer glow and the bright text stand out more.
- **Sleepy night sky:** a pale crescent moon with a tiny star rests between
  the header label and the 10:00 PM clock. Fifteen small four-point stars in
  pastel lavender, icy blue and faint moonlight gold twinkle gently in the open
  field as the countdown/hover frames refresh.
- **Counting-sheep loop:** in the interactive preview, the fluffy white sheep
  is enlarged about 1.46x. Its stage starts at the **F** in “Fidget as long as
  you like” and runs right to just before **Close**. Vertically it sits in the
  middle of the open space between the warning message above and the top of the
  F glyph below, with equal breathing room on both sides, so it never covers
  the lettering. It trots right across a strip of mint-green midnight grass
  with tiny moonlit flowers, leaps over a glowing lavender fence, lands near
  the button, fades, and repeats every 2.4 seconds.
  On the real warning card and the short timed preview, the sheep uses the
  compact free gap after the countdown so the time left stays fully readable.
  The animation lives on a transparent RGBA strip, runs at about 25 fps while
  the card is open, and updates only that small strip rather than redrawing
  the whole card.
- **Smooth corners:** the card has a 27-unit corner radius drawn through a 3x
  supersampled antialiased mask. It is rendered at the real Windows pixel size
  (for example 645 x 420 at 125% scaling) instead of being stretched by the OS,
  so the text, gradient and glow stay crisp.
- **Smooth pointer glow:** moving the mouse over the card eases a soft glowing
  light toward the pointer and smoothly lights the nearby micro-buttons. The
  light softly trails movement and fades out gently when the mouse leaves
  instead of snapping between states.
- **Gapless transparent micro-buttons:** the whole card is paved edge-to-edge
  with **6,144** tiny decorative buttons in a 96 x 64 grid. They share exact
  pixel edges, so there are no gaps or hairlines. At rest every button is
  completely transparent and the dark gradient is uninterrupted. Under the
  pointer they reveal themselves as a glowing mosaic that fades smoothly with
  distance, making the background itself seem to light up. Clicking the field
  sends a fading circular ripple of light through them; it has no effect on
  the countdown or shutdown.
- **No instruction line:** the little hint text was removed, leaving the card
  uncluttered.
- The real controls remain obvious: **Shut down now** (lavender-to-sky-blue
  gradient pill) and **Hide** (frosted dark pill). The preview shows **Close**
  instead and says that no shutdown is scheduled.

## Change the daily times

Double-click [Set_Schedule.bat](Set_Schedule.bat). It asks for the warning time
and automatic shutdown time in 24-hour `HH:MM` format, using the current times
as defaults. For example:

```text
Warning time (HH:MM) [21:55]: 21:30
Automatic shutdown time (HH:MM) [22:00]: 22:15
```

The script validates that the warning is earlier than the shutdown, saves the
times to `%LOCALAPPDATA%\BedtimeGuardian\config.json`, clears today's old
schedule state, and restarts the scheduled task so the change takes effect
immediately. The warning card, its countdown text, the 10:00 PM clock label,
the preview, and the native toast all use your configured times.

You can also pass both times directly from a terminal:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\bedtime_guardian\Set_Schedule.ps1 21:30 22:15

# Save only (then restart the task / sign out and in yourself):
python .\bedtime_guardian\bedtime_guardian.py --set-schedule 21:30 22:15
```

The warning and shutdown need to be on the same local calendar day, with the
warning earlier. With no saved config the defaults are **21:55** and **22:00**.
`--status` shows the currently saved times.

## Good to know

- **You chose automatic shutdown at 10:00 PM.** The shutdown is forced; apps
  with unsaved work can lose it. Save when the 9:55 PM warning appears.
- **You stay in control of the warning card.** **Hide** closes the card for
  that evening but does not cancel the scheduled shutdown. **Shut down now**
  starts the shutdown immediately if you want to finish early.
- **The warning cannot cancel the shutdown.** Bedtime Guardian is meant as a
  fixed daily bedtime routine; use the uninstaller below to turn it off.
- **Short sleep/resume:** If you were warned at 9:55 PM, then the laptop slept
  through 10:00 PM, it still shuts down when it wakes within the 10-minute
  grace period. After that it waits for the next evening.
- **Safe late start:** If the laptop was off or asleep before 9:55 PM and is
  first started after 10:00 PM, it does **not** shut down retroactively. The
  next reminder is the next evening at 9:55 PM.
- **Logging in late:** If you sign in between 9:55 PM and 10:00 PM, the warning
  is shown immediately with the time actually remaining, and the 10:00 PM
  shutdown still happens.
- **Locked screen:** The process keeps running and still starts the shutdown at
  10:00 PM. The custom card may be behind the lock screen; it appears when you
  unlock if Windows has not started shutting down yet.
- **Signed out or powered off:** The scheduler runs in your Windows user
  session, so it cannot warn or shut down while nobody is signed in.
- **Clock:** Times follow this computer's local wall clock. The schedule is
  tested across daylight-saving changes, although China Standard Time does not
  currently observe DST.

## Preview or check it

All of these are harmless and do **not** start a shutdown.

```powershell
# From the workspace root:
python .\bedtime_guardian\bedtime_guardian.py --status

# Show the warning card + native test toast for 20 seconds.
# The preview card says TEST PREVIEW and has a Close button instead of Shut down now.
powershell -NoProfile -ExecutionPolicy Bypass -File .\bedtime_guardian\Test_Notification.ps1
```

You can also double-click [Preview_Test.bat](Preview_Test.bat) for the same
preview, or run `bedtime_guardian.py` with no arguments for the status summary.

### Launch the fidget card

Double-click [Launch_Preview.bat](Launch_Preview.bat) to open the interactive
fidget card in the bottom-right corner. It stays open so you can hover, click
the micro-buttons, and play with the glow for as long as you like. The card is
clearly labelled as a preview and has a **Close** button instead of the real
shutdown button; **Escape** also closes it. It never schedules or triggers a
shutdown.

From a terminal, the same launch is:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\bedtime_guardian\Test_Notification.ps1 -StayOpen
```

The shorter 20-second preview above is still available for a quick check.

The status output reports whether the scheduler is running, the next warning
and shutdown times, whether today's events are done, and where the log/state
files live.

## Turn it off or reinstall

Double-click [Uninstall_Bedtime_Guardian.bat](Uninstall_Bedtime_Guardian.bat)
to stop the scheduler and remove the Windows scheduled task. Logs and daily
state stay in `%LOCALAPPDATA%\BedtimeGuardian` so you can inspect them. To
remove those too:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\bedtime_guardian\uninstall.ps1 -PurgeData
```

To install again (or install from a copied `bedtime_guardian` folder), run
[Install_Bedtime_Guardian.bat](Install_Bedtime_Guardian.bat). The installer:

1. finds the installed `python.exe` / `pythonw.exe`;
2. checks for Pillow and installs it with pip only if the UI dependency is
   missing;
3. registers the per-user task `Bedtime Guardian` with an **At log on** trigger
   for the current user;
4. configures it to restart up to 999 times, one minute apart, if the process
   ever fails, to keep running on battery, and to ignore duplicate starts;
5. starts the task immediately and confirms it entered the **Running** state.

The installed task action is equivalent to:

```text
pythonw.exe "<project-folder>\bedtime_guardian.py" --run
```

Keep the extracted project folder in a stable location. If you move it, run
the installer again from the new location.

## Files

| File | Purpose |
| --- | --- |
| [`bedtime_guardian.py`](bedtime_guardian.py) | Scheduler, local clock rules, daily state, shutdown integration, and CLI. |
| [`fidget_card.py`](fidget_card.py) | Pillow-drawn HD card, pointer glow, fidget button grid, ripples, rounded mask, and DPI-aware Tk window. |
| [`requirements.txt`](requirements.txt) | The one UI dependency: `Pillow>=10.0.0`. |
| [`notify.ps1`](notify.ps1) | Builds and posts the native Windows toast. |
| [`install.ps1`](install.ps1) / [`uninstall.ps1`](uninstall.ps1) | Register/start or stop/remove the per-user scheduled task. |
| [`Install_Bedtime_Guardian.bat`](Install_Bedtime_Guardian.bat) / [`Uninstall_Bedtime_Guardian.bat`](Uninstall_Bedtime_Guardian.bat) | Double-click wrappers for the two scripts above. |
| [`Set_Schedule.ps1`](Set_Schedule.ps1) / [`Set_Schedule.bat`](Set_Schedule.bat) | Prompt for new daily warning/shutdown times, validate them, save the config, and restart the task. |
| [`INSTALL.md`](INSTALL.md) | Short step-by-step installation guide for a fresh copy or extracted release. |
| [`Launch_Preview.bat`](Launch_Preview.bat) | Launches the interactive fidget preview and leaves it open until closed. |
| [`Test_Notification.ps1`](Test_Notification.ps1) / [`Preview_Test.bat`](Preview_Test.bat) | Harmless 20-second preview; `-StayOpen` launches the persistent interactive preview. |
| [`tests/test_bedtime_guardian.py`](tests/test_bedtime_guardian.py) / [`tests/test_fidget_card.py`](tests/test_fidget_card.py) | Tests for timing, boundaries, state, shutdown handling, HD rendering, rounded corners, pointer glow, ripples, and the removed hint text. |
| [`screenshots/preview_sheep.png`](screenshots/preview_sheep.png) / [`screenshots/preview_sheep_jump.png`](screenshots/preview_sheep_jump.png) / [`screenshots/bedtime_warning.png`](screenshots/bedtime_warning.png) / [`screenshots/bedtime_warning_ripple.png`](screenshots/bedtime_warning_ripple.png) | The sheep perched on the F, its leap apex, the real warning card with pointer glow, and a click ripple. |

### Runtime files (outside the project)

- `%LOCALAPPDATA%\BedtimeGuardian\config.json` — optional saved schedule
  (`warning_time` and `shutdown_time` in 24-hour `HH:MM`). Created by
  `Set_Schedule.bat` or `--set-schedule`.
- `%LOCALAPPDATA%\BedtimeGuardian\bedtime_guardian.log` — timestamped event
  and error log (rotated at 1 MB, up to three backups).
- `%LOCALAPPDATA%\BedtimeGuardian\state.json` — today's `warning_day` and
  `shutdown_day` markers so a restart cannot double-notify or double-shut-down.
- `%LOCALAPPDATA%\BedtimeGuardian\daemon.pid` — PID of the running scheduler,
  used by the installer/uninstaller to stop the right background process.

## How the timing is made reliable

- The core schedule is a pair of **local wall-clock times** (default 21:55 and
  22:00, or your saved `config.json` values).
  Each loop reads the current local date/time and compares it with today's
  aware event datetimes; it does not rely on elapsed sleep duration alone, so
  clock changes and resume from sleep are re-evaluated against the real clock.
- `seconds_until_next_check()` sleeps at most until the next event and never
  more than 30 seconds, so a moved clock is picked up quickly. In normal
  operation at 22:00 it wakes directly on the target time.
- Each day's `warning_day` and `shutdown_day` are stored atomically in JSON.
  Saving before the notification/shutdown action is dispatched prevents a
  repeated action if the process restarts.
- A short 10-minute catch-up window handles sleep/resume after the 9:55 PM
  warning. Shutdown catch-up requires that today's warning was actually shown,
  which avoids a surprise shutdown on a first boot after 10 PM.
- A named Windows mutex allows only one scheduler instance at a time.
- Unexpected errors are logged and contained inside the loop; a fatal process
  exit is restarted by Task Scheduler.

## Tests

From the `bedtime_guardian` folder:

```powershell
python -m unittest discover -s tests -v
```

The 49 tests cover exact boundary times, one warning/shutdown per day, a fresh
start after 10 PM, short sleep/resume behavior, late login, failed shutdown
notification, corrupt state, DST wall-clock dates, poll delays, state
round-tripping, and the exact Windows shutdown command/arguments. The UI tests
also check the 645 x 420 HD path, antialiased rounded corners, localised
pointer brightening, partial-strength glow fading, visible click ripples,
preview content, the removed instruction text, the dense cool-toned
gapless micro-button field (transparent at rest and lit by the pointer), the
twinkling star field, the crescent moon, the transparent looping sheep-over-
fence animation and its footer placement, and the launch-preview
command-line switch. Config tests cover parsing, validation, saving/loading
custom times, invalid-config fallback, the CLI setter, and dynamic card labels.
Shutdown is mocked in tests; the tests never shut down the laptop.
