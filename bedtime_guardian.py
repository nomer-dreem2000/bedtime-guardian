"""Bedtime Guardian: a daily, local-time warning and automatic shutdown.

The scheduler uses only the Python standard library.  It runs when the user
logs on (registered by install.ps1), keeps one day's warning/shutdown state,
shows an animated fidget warning card plus a native Windows toast at the
warning time, and asks Windows to shut down at the scheduled time.  The card is
drawn by fidget_card.py using Pillow.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
import math
import os
import subprocess
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, time as datetime_time, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Callable, Literal, Protocol

APP_NAME = "Bedtime Guardian"
VERSION = "1.12.0"
TASK_NAME = "Bedtime Guardian"
DEFAULT_WARNING_TIME = datetime_time(21, 55)
DEFAULT_SHUTDOWN_TIME = datetime_time(22, 0)
DEFAULT_CATCH_UP_WINDOW = timedelta(minutes=10)
MAX_POLL_SECONDS = 30.0
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MUTEX_NAME = r"Local\BedtimeGuardian.Daemon"

logger = logging.getLogger("bedtime_guardian")


# ---------------------------------------------------------------------------
# Clock and scheduling rules
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Schedule:
    """The local wall-clock times that drive Bedtime Guardian."""

    warning_time: datetime_time = DEFAULT_WARNING_TIME
    shutdown_time: datetime_time = DEFAULT_SHUTDOWN_TIME
    catch_up_window: timedelta = DEFAULT_CATCH_UP_WINDOW

    def __post_init__(self) -> None:
        if self.warning_time >= self.shutdown_time:
            raise ValueError("warning time must be earlier than shutdown time")
        if self.catch_up_window < timedelta(0):
            raise ValueError("catch-up window cannot be negative")

    def warning_at(self, now: datetime) -> datetime:
        return datetime.combine(now.date(), self.warning_time, tzinfo=now.tzinfo)

    def shutdown_at(self, now: datetime) -> datetime:
        return datetime.combine(now.date(), self.shutdown_time, tzinfo=now.tzinfo)


def parse_hhmm(value: str) -> datetime_time:
    """Parse a friendly 24-hour time such as ``21:30`` into a time object."""

    raw = str(value).strip()
    for pattern in ("%H:%M", "%I:%M %p"):
        try:
            return datetime.strptime(raw.upper(), pattern).time().replace(
                second=0, microsecond=0
            )
        except ValueError:
            continue
    raise ValueError(
        f"invalid time {value!r}; use 24-hour HH:MM such as 21:55 or 22:00"
    )


def config_path(data_dir: Path | None = None) -> Path:
    return (data_dir or default_data_dir()) / "config.json"


def load_schedule(data_dir: Path | None = None) -> Schedule:
    """Read the saved daily times, falling back to 21:55 / 22:00."""

    path = config_path(data_dir)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Schedule()
    except (OSError, ValueError, TypeError) as error:
        logger.warning("Could not read schedule config %s: %s", path, error)
        return Schedule()
    if not isinstance(raw, dict):
        logger.warning("Ignoring invalid schedule config %s", path)
        return Schedule()
    try:
        warning = parse_hhmm(str(raw.get("warning_time", "21:55")))
        shutdown = parse_hhmm(str(raw.get("shutdown_time", "22:00")))
        return Schedule(warning_time=warning, shutdown_time=shutdown)
    except ValueError as error:
        logger.warning("Ignoring invalid schedule config %s: %s", path, error)
        return Schedule()


def save_schedule(data_dir: Path, schedule: Schedule) -> Path:
    """Atomically write the two local wall-clock times to config.json."""

    path = config_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    payload = {
        "warning_time": schedule.warning_time.strftime("%H:%M"),
        "shutdown_time": schedule.shutdown_time.strftime("%H:%M"),
    }
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    return path


@dataclass
class DailyState:
    """Events already handled for a local calendar day."""

    warning_day: str | None = None
    shutdown_day: str | None = None


Event = Literal["warn", "shutdown"]


def decide(now: datetime, state: DailyState, schedule: Schedule) -> Event | None:
    """Return the event due at ``now``, if any.

    The warning stays eligible until the shutdown time (so logging on at 21:58
    still gives a useful warning).  Shutdown can run at its exact time or catch
    up after a short sleep/resume, but only if that day's warning was shown.
    That avoids a surprise shutdown when the laptop is first turned on after
    10 PM.  State is keyed by local calendar date, so a new day starts fresh.
    """

    today = now.date().isoformat()
    warning_at = schedule.warning_at(now)
    shutdown_at = schedule.shutdown_at(now)

    if (
        state.shutdown_day != today
        and state.warning_day == today
        and shutdown_at <= now <= shutdown_at + schedule.catch_up_window
    ):
        return "shutdown"

    if state.warning_day != today and warning_at <= now < shutdown_at:
        return "warn"

    return None


def seconds_until_next_check(
    now: datetime,
    state: DailyState,
    schedule: Schedule,
    *,
    max_delay: float = MAX_POLL_SECONDS,
) -> float:
    """Return how long to wait before checking the wall clock again."""

    today = now.date()
    today_key = today.isoformat()
    candidates: list[datetime] = []
    warning_at = schedule.warning_at(now)
    shutdown_at = schedule.shutdown_at(now)

    if state.warning_day != today_key and now < warning_at:
        candidates.append(warning_at)

    if state.shutdown_day != today_key:
        if now < shutdown_at:
            candidates.append(shutdown_at)
        elif state.warning_day == today_key and now <= shutdown_at + schedule.catch_up_window:
            # An event is due right now.  Return the minimum delay so the loop
            # re-evaluates it without spinning at full CPU speed.
            return 0.01

    tomorrow = today + timedelta(days=1)
    candidates.append(
        datetime.combine(tomorrow, schedule.warning_time, tzinfo=now.tzinfo)
    )
    delay = min((candidate - now).total_seconds() for candidate in candidates)
    return max(0.01, min(delay, max_delay))


def local_now() -> datetime:
    """Current local time as a timezone-aware datetime."""

    return datetime.now().astimezone()


def format_clock(value: datetime_time) -> str:
    """Format a time for the reminder text, e.g. 22:00 -> ``10:00 PM``."""

    hour = value.hour % 12 or 12
    suffix = "AM" if value.hour < 12 else "PM"
    return f"{hour}:{value.minute:02d} {suffix}"


def warning_copy(
    seconds_left: float, shutdown_time: datetime_time
) -> tuple[str, str]:
    """Build the title and body used by the warning."""

    minutes = max(1, math.ceil(max(0.0, seconds_left) / 60.0))
    minute_word = "minute" if minutes == 1 else "minutes"
    title = f"Bedtime in {minutes} {minute_word}"
    body = (
        f"Your laptop will shut down automatically at {format_clock(shutdown_time)}.\n"
        "Save your work now."
    )
    return title, body


# ---------------------------------------------------------------------------
# Persistent daily state
# ---------------------------------------------------------------------------


class StateStore:
    """Tiny atomic JSON store for the two per-day markers."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> DailyState:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return DailyState()
        except (OSError, ValueError, TypeError) as error:
            logger.warning("Could not read state file %s: %s", self.path, error)
            return DailyState()

        if not isinstance(raw, dict):
            logger.warning("Ignoring invalid state file %s", self.path)
            return DailyState()
        warning_day = raw.get("warning_day")
        shutdown_day = raw.get("shutdown_day")
        return DailyState(
            warning_day=warning_day if isinstance(warning_day, str) else None,
            shutdown_day=shutdown_day if isinstance(shutdown_day, str) else None,
        )

    def save(self, state: DailyState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        payload = {
            "warning_day": state.warning_day,
            "shutdown_day": state.shutdown_day,
        }
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, self.path)


# ---------------------------------------------------------------------------
# Windows shutdown and notification integration
# ---------------------------------------------------------------------------


def shutdown_command() -> list[str]:
    """Build the command that initiates an immediate, forced shutdown."""

    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    executable = Path(system_root) / "System32" / "shutdown.exe"
    return [str(executable), "/s", "/f", "/t", "0"]


def initiate_shutdown(
    command_runner: Callable[..., Any] | None = None,
) -> bool:
    """Ask Windows to shut down now.  Returns True if the command succeeded."""

    runner = command_runner or subprocess.run
    command = shutdown_command()
    try:
        completed = runner(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=15,
            check=False,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        logger.exception("Could not start the Windows shutdown command")
        return False

    if completed.returncode != 0:
        detail = (getattr(completed, "stderr", "") or "").strip()
        logger.error(
            "Windows shutdown command failed (exit %s): %s",
            completed.returncode,
            detail or "no error text",
        )
        return False

    logger.info("Windows shutdown command accepted")
    return True


class Notifier(Protocol):
    def send_warning(
        self, title: str, message: str, *, deadline_epoch: float
    ) -> None: ...

    def send_shutdown_failed(self, title: str, message: str) -> None: ...


def _pythonw_executable() -> str:
    candidate = Path(sys.executable).with_name("pythonw.exe")
    return str(candidate) if candidate.exists() else sys.executable


class WindowsNotifier:
    """Shows a native toast and launches the always-on-top warning card."""

    def __init__(
        self,
        script_path: Path | None = None,
        *,
        powershell: str | None = None,
        pythonw: str | None = None,
    ) -> None:
        self.script_path = (
            script_path or Path(__file__).resolve()
        ).resolve()
        self.notify_script = self.script_path.parent / "notify.ps1"
        system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        self.powershell = powershell or str(
            system_root
            / "System32"
            / "WindowsPowerShell"
            / "v1.0"
            / "powershell.exe"
        )
        self.pythonw = pythonw or _pythonw_executable()

    def _toast(
        self,
        title: str,
        message: str,
        *,
        duration: str = "long",
        silent: bool = True,
        wait: bool = True,
    ) -> bool:
        command = [
            self.powershell,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(self.notify_script),
            "-Title",
            title,
            "-Message",
            message,
            "-Duration",
            duration,
            "-AppId",
            APP_NAME,
        ]
        if silent:
            command.append("-Silent")

        try:
            if wait:
                completed = subprocess.run(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=15,
                    check=False,
                    creationflags=CREATE_NO_WINDOW,
                )
                if completed.returncode != 0:
                    detail = (completed.stderr or "").strip()
                    logger.warning(
                        "Native Windows toast failed (exit %s): %s",
                        completed.returncode,
                        detail or "no error text",
                    )
                    return False
                return True

            subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                close_fds=True,
            )
            return True
        except Exception:
            logger.exception("Could not show the native Windows toast")
            return False

    def _spawn_warning_window(self, deadline_epoch: float) -> bool:
        command = [
            self.pythonw,
            str(self.script_path),
            "--show-warning-window",
            repr(float(deadline_epoch)),
        ]
        try:
            subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=str(self.script_path.parent),
                creationflags=CREATE_NO_WINDOW,
                close_fds=True,
            )
            return True
        except Exception:
            logger.exception("Could not launch the warning card")
            return False

    def send_warning(
        self, title: str, message: str, *, deadline_epoch: float
    ) -> None:
        # The card is the visible in-session notification; the native toast
        # stays in the Windows notification centre as well.  Start the card
        # first so it appears immediately.
        window_ok = self._spawn_warning_window(deadline_epoch)
        toast_ok = self._toast(
            title,
            message.replace("\n", " "),
            duration="long",
            silent=True,
            wait=True,
        )
        if not window_ok and not toast_ok:
            logger.error("Both the warning card and native toast failed")

    def send_shutdown_failed(self, title: str, message: str) -> None:
        self._toast(title, message, duration="long", silent=False, wait=True)

    def show_test_notification(self, preview_seconds: int = 20) -> None:
        self._toast(
            "Bedtime Guardian - test",
            "This is a preview of your bedtime warning. No shutdown is scheduled.",
            duration="short",
            silent=True,
            wait=True,
        )
        show_warning_window(
            deadline_epoch=time.time() + preview_seconds, preview=True
        )


# ---------------------------------------------------------------------------
# Warning card integration (drawn by fidget_card.py with Pillow + Tk)
# ---------------------------------------------------------------------------


def _play_alert_sound() -> None:
    try:
        import winsound

        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
    except Exception:
        pass


def show_warning_window(
    *,
    deadline_epoch: float,
    preview: bool = False,
    preview_until_close: bool = False,
    grace_seconds: float | None = None,
) -> None:
    """Show the always-on-top fidget card for a warning or harmless preview."""

    from fidget_card import show_warning_window as show_fidget_card

    schedule = load_schedule()
    show_fidget_card(
        deadline_epoch=deadline_epoch,
        preview=preview,
        preview_until_close=preview_until_close,
        grace_seconds=grace_seconds,
        warning_label=format_clock(schedule.warning_time),
        shutdown_label=format_clock(schedule.shutdown_time),
        on_shutdown=initiate_shutdown,
        on_alert=_play_alert_sound,
    )


# ---------------------------------------------------------------------------
# Long-running daemon
# ---------------------------------------------------------------------------


class SingleInstance:
    """Hold a named Windows mutex for the lifetime of the daemon."""

    def __init__(self, name: str = MUTEX_NAME) -> None:
        self.name = name
        self.handle: int | None = None

    def acquire(self) -> bool:
        if os.name != "nt":
            return True
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        handle = kernel32.CreateMutexW(None, False, self.name)
        error = ctypes.get_last_error()
        if not handle:
            logger.error("Could not create single-instance mutex (error %s)", error)
            return False
        self.handle = int(handle)
        return error != 183  # ERROR_ALREADY_EXISTS


def is_daemon_running(name: str = MUTEX_NAME) -> bool:
    if os.name != "nt":
        return False
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.OpenMutexW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.OpenMutexW(0x00100000, False, name)  # SYNCHRONIZE
        if handle:
            kernel32.CloseHandle(handle)
            return True
    except Exception:
        pass
    return False


class BedtimeDaemon:
    """Processes due events using an injectable clock and actions."""

    def __init__(
        self,
        *,
        schedule: Schedule | None = None,
        store: StateStore | None = None,
        notifier: Notifier | None = None,
        clock: Callable[[], datetime] = local_now,
        sleeper: Callable[[float], None] = time.sleep,
        shutdown_runner: Callable[..., Any] | None = None,
    ) -> None:
        self.schedule = schedule or Schedule()
        self.store = store
        self.notifier = notifier
        self.clock = clock
        self.sleeper = sleeper
        self.shutdown_runner = shutdown_runner

    def run(self, *, max_ticks: int | None = None) -> None:
        state = self.store.load() if self.store is not None else DailyState()
        now = self.clock()
        logger.info(
            "%s %s started (pid %s); warning %s, shutdown %s, local time %s",
            APP_NAME,
            VERSION,
            os.getpid(),
            self.schedule.warning_time.strftime("%H:%M"),
            self.schedule.shutdown_time.strftime("%H:%M"),
            now.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z%z"),
        )

        ticks = 0
        while max_ticks is None or ticks < max_ticks:
            ticks += 1
            try:
                event = decide(now, state, self.schedule)
                if event == "warn":
                    self._handle_warning(now, state)
                elif event == "shutdown":
                    self._handle_shutdown(now, state)
                delay = seconds_until_next_check(now, state, self.schedule)
            except Exception:
                logger.exception("Unexpected error while processing the bedtime schedule")
                delay = 1.0

            if max_ticks is not None and ticks >= max_ticks:
                break
            self.sleeper(delay)
            now = self.clock()

    def _persist(self, state: DailyState) -> None:
        if self.store is None:
            return
        try:
            self.store.save(state)
        except Exception:
            logger.exception("Could not save daily state to %s", self.store.path)

    def _handle_warning(self, now: datetime, state: DailyState) -> None:
        today = now.date().isoformat()
        state.warning_day = today
        self._persist(state)
        shutdown_at = self.schedule.shutdown_at(now)
        seconds_left = max(0.0, (shutdown_at - now).total_seconds())
        title, message = warning_copy(seconds_left, self.schedule.shutdown_time)
        logger.info("Showing 10 PM warning: %s", title)
        if self.notifier is not None:
            try:
                self.notifier.send_warning(
                    title, message, deadline_epoch=shutdown_at.timestamp()
                )
            except Exception:
                logger.exception("Unexpected error from the notification service")

    def _handle_shutdown(self, now: datetime, state: DailyState) -> None:
        today = now.date().isoformat()
        state.shutdown_day = today
        self._persist(state)
        logger.info("10 PM shutdown time reached; asking Windows to shut down")
        if initiate_shutdown(self.shutdown_runner):
            return
        logger.error("Automatic shutdown failed; notifying the user")
        if self.notifier is not None:
            try:
                self.notifier.send_shutdown_failed(
                    "Automatic shutdown failed",
                    "Bedtime Guardian could not start the Windows shutdown. "
                    "Please save your work and shut down manually.",
                )
            except Exception:
                logger.exception("Could not show the shutdown-failure notification")


# ---------------------------------------------------------------------------
# Data paths, logging, status, and command line
# ---------------------------------------------------------------------------


def default_data_dir() -> Path:
    override = os.environ.get("BEDTIME_GUARDIAN_DATA_DIR")
    if override:
        return Path(override).expanduser()
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "BedtimeGuardian"
    return Path.home() / ".bedtime_guardian"


def configure_logging(data_dir: Path, *, console: bool = False) -> None:
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    data_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        data_dir / "bedtime_guardian.log",
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    )
    logger.addHandler(file_handler)
    if console:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        logger.addHandler(stream_handler)


def next_events(
    now: datetime, state: DailyState, schedule: Schedule
) -> tuple[datetime, datetime]:
    """Return the next warning and shutdown datetimes for a status display."""

    today_key = now.date().isoformat()
    tomorrow = now.date() + timedelta(days=1)
    tomorrow_warning = datetime.combine(
        tomorrow, schedule.warning_time, tzinfo=now.tzinfo
    )
    tomorrow_shutdown = datetime.combine(
        tomorrow, schedule.shutdown_time, tzinfo=now.tzinfo
    )
    warning_at = schedule.warning_at(now)
    shutdown_at = schedule.shutdown_at(now)

    if state.warning_day == today_key:
        next_warning = tomorrow_warning
    elif now < warning_at:
        next_warning = warning_at
    elif now < shutdown_at:
        next_warning = now  # a late login catch-up warning is due immediately
    else:
        next_warning = tomorrow_warning

    if state.shutdown_day == today_key:
        next_shutdown = tomorrow_shutdown
    elif now < shutdown_at:
        next_shutdown = shutdown_at
    elif (
        state.warning_day == today_key
        and now <= shutdown_at + schedule.catch_up_window
    ):
        next_shutdown = now  # short sleep/resume catch-up is due immediately
    else:
        next_shutdown = tomorrow_shutdown
    return next_warning, next_shutdown


def _duration_text(seconds: float) -> str:
    if seconds < 0:
        return "now"
    total_minutes = max(0, int(seconds // 60))
    hours, minutes = divmod(total_minutes, 60)
    if hours and minutes:
        return f"{hours}h {minutes}m"
    if hours:
        return f"{hours}h"
    if minutes:
        return f"{minutes}m"
    return "under 1m"


def print_status(data_dir: Path | None = None) -> None:
    data_dir = data_dir or default_data_dir()
    schedule = load_schedule(data_dir)
    now = local_now()
    state = StateStore(data_dir / "state.json").load()
    upcoming_warning, upcoming_shutdown = next_events(now, state, schedule)
    print(APP_NAME)
    print(f"  Status:       {'running' if is_daemon_running() else 'not running'}")
    print(f"  Local time:   {now.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print(
        f"  Daily warning:  {schedule.warning_time.strftime('%H:%M')} "
        f"({format_clock(schedule.warning_time)})"
    )
    print(
        f"  Daily shutdown: {schedule.shutdown_time.strftime('%H:%M')} "
        f"({format_clock(schedule.shutdown_time)}), automatic"
    )
    print(
        "  Next warning:  "
        f"{upcoming_warning.strftime('%Y-%m-%d %H:%M')} "
        f"(in {_duration_text((upcoming_warning - now).total_seconds())})"
    )
    print(
        "  Next shutdown: "
        f"{upcoming_shutdown.strftime('%Y-%m-%d %H:%M')} "
        f"(in {_duration_text((upcoming_shutdown - now).total_seconds())})"
    )
    print(f"  Today done:   warning={'yes' if state.warning_day == now.date().isoformat() else 'no'}, "
          f"shutdown={'yes' if state.shutdown_day == now.date().isoformat() else 'no'}")
    print(f"  State file:   {data_dir / 'state.json'}")
    print(f"  Log file:     {data_dir / 'bedtime_guardian.log'}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bedtime_guardian.py",
        description=(
            "Daily 9:55 PM bedtime warning and 10:00 PM automatic Windows shutdown."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--run",
        action="store_true",
        help="run the daily background scheduler (normally started by Windows)",
    )
    group.add_argument(
        "--status",
        action="store_true",
        help="show whether the scheduler is running and when the next events occur",
    )
    group.add_argument(
        "--test-notification",
        action="store_true",
        help="show a harmless preview card + native toast; never shuts down",
    )
    group.add_argument(
        "--launch-preview",
        action="store_true",
        help="open the interactive fidget card and leave it open until you close it",
    )
    group.add_argument(
        "--set-schedule",
        nargs=2,
        metavar=("WARNING", "SHUTDOWN"),
        help=(
            "save new daily times in 24-hour HH:MM (for example --set-schedule "
            "21:30 22:15); run Set_Schedule.bat to also restart the task"
        ),
    )
    parser.add_argument(
        "--show-warning-window",
        type=float,
        metavar="UNIX_TIME",
        help=argparse.SUPPRESS,
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    data_dir = default_data_dir()

    if args.set_schedule is not None:
        try:
            warning = parse_hhmm(args.set_schedule[0])
            shutdown = parse_hhmm(args.set_schedule[1])
            schedule = Schedule(warning_time=warning, shutdown_time=shutdown)
        except ValueError as error:
            parser.error(str(error))
        path = save_schedule(data_dir, schedule)
        try:
            (data_dir / "state.json").unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not clear today's old schedule state")
        print(
            f"Saved schedule in {path}:\n"
            f"  Warning:  {schedule.warning_time.strftime('%H:%M')} "
            f"({format_clock(schedule.warning_time)})\n"
            f"  Shutdown: {schedule.shutdown_time.strftime('%H:%M')} "
            f"({format_clock(schedule.shutdown_time)}), automatic"
        )
        print(
            "Restart Bedtime Guardian to apply it; Set_Schedule.bat does that "
            "for you automatically."
        )
        return 0

    if args.show_warning_window is not None:
        show_warning_window(deadline_epoch=args.show_warning_window)
        return 0

    if args.test_notification:
        configure_logging(data_dir, console=True)
        WindowsNotifier().show_test_notification()
        return 0

    if args.launch_preview:
        show_warning_window(
            deadline_epoch=time.time(),
            preview=True,
            preview_until_close=True,
        )
        return 0

    if args.status:
        print_status(data_dir)
        return 0

    if not args.run:
        print_status(data_dir)
        return 0

    configure_logging(data_dir)
    instance = SingleInstance()
    if not instance.acquire():
        logger.info("Another Bedtime Guardian scheduler is already running; exiting")
        return 0

    pid_path = data_dir / "daemon.pid"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        pid_path.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        logger.exception("Could not write %s", pid_path)

    daemon = BedtimeDaemon(
        schedule=load_schedule(data_dir),
        store=StateStore(data_dir / "state.json"),
        notifier=WindowsNotifier(),
    )
    try:
        daemon.run()
    except KeyboardInterrupt:
        logger.info("Bedtime Guardian scheduler stopped by the user")
    except Exception:
        logger.exception("Bedtime Guardian scheduler stopped unexpectedly")
        return 1
    finally:
        try:
            if pid_path.exists() and pid_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                pid_path.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
