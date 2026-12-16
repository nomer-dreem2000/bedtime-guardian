# Bedtime Guardian — Installation Guide

Bedtime Guardian shows a friendly on-screen bedtime warning, then automatically
shuts down Windows at the time you choose. By default it warns at **9:55 PM**
and shuts down at **10:00 PM**, every day, in your local time.

![Bedtime Guardian preview](screenshots/preview_sheep_jump.png)

## What you need

| Requirement | Notes |
| --- | --- |
| Windows 10 or Windows 11 | Tested on Windows 11. |
| Python 3.10 or newer | The standard python.org installer is fine. Tick **Add python.exe to PATH** when installing Python. |
| PowerShell 5.1 | Already included with Windows. |
| [Pillow](https://python-pillow.org/) 10+ | Used to draw the animated card. The installer installs it automatically with pip if it is missing. |
| Internet | Needed only for the first setup if Pillow is not installed yet. After that, everything is local. |

No administrator password is needed. The scheduled task runs as your normal
Windows user and only while you are signed in.

## Install in four steps

1. Download the release ZIP or copy the whole `bedtime_guardian` folder onto
   your computer and extract it if needed. Keep all files together.
2. Double-click **`Install_Bedtime_Guardian.bat`**.
3. Wait for the window to say **“Installed and running.”** The installer:
   - finds your installed `python.exe` / `pythonw.exe`;
   - checks for Pillow and installs it with pip only if needed;
   - registers a per-user Windows scheduled task named **Bedtime Guardian**
     that starts when you sign in;
   - enables restart-on-failure (up to 999 attempts, one minute apart), battery
     operation, and duplicate-start protection;
   - starts the task now and confirms it is running.
4. Double-click **`Launch_Preview.bat`** to try the card immediately. It is a
   harmless interactive preview — click **Close** or press **Escape** when
   done.

> If Windows shows a “protected your PC” / SmartScreen prompt for the
> downloaded BAT file, choose **More info → Run anyway**. These are plain
> readable PowerShell/Python scripts in this folder. If downloaded files are
> blocked, right-click the ZIP before extracting → **Properties → Unblock**.

## Set the times you want

Double-click **`Set_Schedule.bat`**. It shows the current times and prompts:

```text
Warning time (HH:MM) [21:55]:
Automatic shutdown time (HH:MM) [22:00]:
```

Enter times on the 24-hour clock, for example `21:30` for 9:30 PM or `22:15`
for 10:15 PM. Press **Enter** to keep the value in brackets.

The warning must be earlier than the shutdown and both must be on the same
local calendar day. The script saves them to
`%LOCALAPPDATA%\BedtimeGuardian\config.json`, clears that day's old state, and
restarts the task automatically.

From a terminal you can also run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Set_Schedule.ps1 21:30 22:15
```

## What happens each day

| When | What |
| --- | --- |
| At your **warning time** (default 9:55 PM) | A topmost starry card fades in at the bottom-right of the main screen, plays an alert sound, and shows a live countdown. A native Windows toast is posted too. |
| At your **shutdown time** (default 10:00 PM) | Windows runs `shutdown.exe /s /f /t 0`. Apps are force-closed, so save your work when the warning appears. |
| When you sign in | The task starts automatically and waits quietly for the next event. |

Useful buttons on the real warning:

- **Hide** closes the card for tonight. The scheduled shutdown still happens.
- **Shut down now** starts the shutdown immediately.
- **Escape** closes the card; it does not cancel the shutdown.

If you were warned and the laptop sleeps through the shutdown time, it catches
up when it wakes within 10 minutes. If it was powered off or asleep before the
warning time, it does not shut down retroactively on a late start; it waits for
the next evening.

## Little things to try

- Hover over the dark card: a violet-to-icy-blue glow eases toward the pointer
  and reveals tiny transparent mosaic buttons that otherwise stay invisible.
- Click the open sky for a fading ripple.
- Watch the enlarged white sheep use the exact same animation stage on both
  the preview and the real warning card: centered above the footer, leaping
  over the lavender fence on its grassy meadow. No sheeps were harmed in the
  process!
- The small **Launch_Preview.bat** preview stays open until you close it and
  never schedules a shutdown.

## Check, change, or remove it

```powershell
# Status: scheduler state, current configured times, next events, log paths
python .\bedtime_guardian.py --status

# Short 20-second preview
powershell -NoProfile -ExecutionPolicy Bypass -File .\Test_Notification.ps1

# Interactive preview that stays open until you close it
powershell -NoProfile -ExecutionPolicy Bypass -File .\Test_Notification.ps1 -StayOpen
```

- **Change times:** double-click `Set_Schedule.bat` (or run
  `python .\bedtime_guardian.py --set-schedule 21:30 22:15` and restart the
  task yourself).
- **Uninstall:** double-click `Uninstall_Bedtime_Guardian.bat`. This removes the
  scheduled task. Logs and settings stay in
  `%LOCALAPPDATA%\BedtimeGuardian`; to remove those too run
  `powershell -ExecutionPolicy Bypass -File .\uninstall.ps1 -PurgeData`.
- **Reinstall / move the folder:** keep the whole folder together and run
  `Install_Bedtime_Guardian.bat` again from the new location. The task action
  points at the current folder, so moving it requires re-running the installer.

## Files and data

Everything in the project is plain Python, PowerShell, text and screenshots.
The app uses no online account and sends no data anywhere.

| Location | Contents |
| --- | --- |
| `bedtime_guardian.py` | Scheduler, notification, shutdown command, config, CLI. |
| `fidget_card.py` | The animated fidget card, stars, moon, sheep, fence, grass. |
| `install.ps1` / `uninstall.ps1` | Task registration and removal. |
| `Set_Schedule.ps1` / `Set_Schedule.bat` | Friendly schedule changer. |
| `Test_Notification.ps1` / `Launch_Preview.bat` | Harmless previews. |
| `tests/` | Automated offline tests (shutdown is mocked). |
| `%LOCALAPPDATA%\BedtimeGuardian\config.json` | Saved warning and shutdown times. |
| `%LOCALAPPDATA%\BedtimeGuardian\bedtime_guardian.log` | Timestamped log of scheduler starts and actions. |
| `%LOCALAPPDATA%\BedtimeGuardian\state.json` | Today's warning/shutdown markers, preventing duplicates. |

## Troubleshooting

- **The installer says Python was not found.** Install Python 3 from python.org
  with “Add python.exe to PATH” enabled, then run the installer again.
- **The card does not appear at the warning time.** Open the scheduler log above
  and run `python .\bedtime_guardian.py --status`. Check that Windows Task
  Scheduler shows **Bedtime Guardian** as Running, and that you are signed in.
- **The native toast was hidden.** Focus Assist / Do Not Disturb can silence
  Windows toasts, but the separate topmost card still appears. The toast also
  remains in Notification Center.
- **Automatic shutdown did not happen.** Windows may block shutdown if the task
  is not running. Check the log for “Windows shutdown command accepted/failed”.
  The warning card remains on screen with a **Shut down now** button as a
  fallback.
- **Task did not restart after changing times.** Run
  `Install_Bedtime_Guardian.bat` again; it replaces and starts the task without
  touching your saved `config.json`.
- **A downloaded script is blocked or execution policy complains.** Use the
  `.bat` files (they pass `-ExecutionPolicy Bypass` for this one process only),
  or right-click the ZIP → Properties → Unblock before extracting.

For the complete feature notes and test instructions see [README.md](README.md).
