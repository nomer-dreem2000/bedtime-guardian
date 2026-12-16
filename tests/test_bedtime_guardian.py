from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, time as datetime_time, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bedtime_guardian as bg  # noqa: E402


UTC_PLUS_8 = timezone(timedelta(hours=8))


def at(hour: int, minute: int, second: float = 0, day: int = 16) -> datetime:
    return datetime(2026, 12, day, hour, minute, int(second), int((second % 1) * 1_000_000), tzinfo=UTC_PLUS_8)


class RecordingNotifier:
    def __init__(self) -> None:
        self.warnings: list[dict[str, object]] = []
        self.failures: list[tuple[str, str]] = []

    def send_warning(self, title: str, message: str, *, deadline_epoch: float) -> None:
        self.warnings.append(
            {"title": title, "message": message, "deadline_epoch": deadline_epoch}
        )

    def send_shutdown_failed(self, title: str, message: str) -> None:
        self.failures.append((title, message))


class RecordingRunner:
    def __init__(self, returncode: int = 0) -> None:
        self.returncode = returncode
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def __call__(self, command: list[str], **kwargs: object) -> SimpleNamespace:
        self.calls.append((command, kwargs))
        return SimpleNamespace(returncode=self.returncode, stderr="", stdout="")


class SequenceClock:
    def __init__(self, values: list[datetime]) -> None:
        self._values = iter(values)

    def __call__(self) -> datetime:
        return next(self._values)


class ScheduleTests(unittest.TestCase):
    def test_formats_clock_in_12_hour_style(self) -> None:
        self.assertEqual(bg.format_clock(datetime_time(0, 0)), "12:00 AM")
        self.assertEqual(bg.format_clock(datetime_time(9, 5)), "9:05 AM")
        self.assertEqual(bg.format_clock(datetime_time(12, 0)), "12:00 PM")
        self.assertEqual(bg.format_clock(datetime_time(22, 0)), "10:00 PM")

    def test_warning_copy_for_five_minutes_and_one_minute(self) -> None:
        title, body = bg.warning_copy(300, datetime_time(22, 0))
        self.assertEqual(title, "Bedtime in 5 minutes")
        self.assertIn("10:00 PM", body)
        self.assertIn("Save your work now.", body)

        self.assertEqual(bg.warning_copy(59, datetime_time(22, 0))[0], "Bedtime in 1 minute")
        self.assertEqual(bg.warning_copy(61, datetime_time(22, 0))[0], "Bedtime in 2 minutes")

    def test_before_warning_time_nothing_is_due(self) -> None:
        self.assertIsNone(bg.decide(at(21, 54, 59.9), bg.DailyState(), bg.Schedule()))

    def test_warning_is_due_at_exactly_955_pm(self) -> None:
        self.assertEqual(bg.decide(at(21, 55), bg.DailyState(), bg.Schedule()), "warn")

    def test_warning_is_shown_only_once_that_day(self) -> None:
        state = bg.DailyState(warning_day="2026-12-16")
        self.assertIsNone(bg.decide(at(21, 56), state, bg.Schedule()))

    def test_shutdown_is_due_at_exactly_1000_pm_after_warning(self) -> None:
        state = bg.DailyState(warning_day="2026-12-16")
        self.assertEqual(bg.decide(at(22, 0), state, bg.Schedule()), "shutdown")

    def test_shutdown_is_not_due_before_1000_pm(self) -> None:
        state = bg.DailyState(warning_day="2026-12-16")
        self.assertIsNone(bg.decide(at(21, 59, 59.9), state, bg.Schedule()))

    def test_fresh_start_between_955_and_1000_still_warns(self) -> None:
        self.assertEqual(bg.decide(at(21, 57), bg.DailyState(), bg.Schedule()), "warn")

    def test_fresh_start_after_1000_does_not_surprise_shutdown(self) -> None:
        self.assertIsNone(
            bg.decide(at(22, 1), bg.DailyState(), bg.Schedule())
        )

    def test_short_sleep_catches_up_only_after_that_days_warning(self) -> None:
        state = bg.DailyState(warning_day="2026-12-16")
        self.assertEqual(bg.decide(at(22, 5), state, bg.Schedule()), "shutdown")
        self.assertEqual(bg.decide(at(22, 10), state, bg.Schedule()), "shutdown")
        self.assertIsNone(bg.decide(at(22, 10, 0.000001), state, bg.Schedule()))
        self.assertIsNone(bg.decide(at(22, 5), bg.DailyState(), bg.Schedule()))

    def test_a_new_local_day_starts_with_clean_state(self) -> None:
        state = bg.DailyState(warning_day="2026-12-15", shutdown_day="2026-12-15")
        self.assertIsNone(bg.decide(at(21, 54, day=16), state, bg.Schedule()))
        self.assertEqual(bg.decide(at(21, 55, day=16), state, bg.Schedule()), "warn")

    def test_invalid_schedule_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            bg.Schedule(warning_time=datetime_time(22, 0), shutdown_time=datetime_time(21, 55))

    def test_wall_clock_schedule_survives_dst_change(self) -> None:
        eastern = ZoneInfo("America/New_York")
        spring_forward = datetime(2026, 3, 8, 21, 55, tzinfo=eastern)
        # DST began earlier that morning; 9:55 PM is still 9:55 PM local time.
        self.assertEqual(spring_forward.utcoffset(), timedelta(hours=-4))
        self.assertEqual(bg.decide(spring_forward, bg.DailyState(), bg.Schedule()), "warn")
        fall_back = datetime(2026, 11, 1, 21, 55, tzinfo=eastern)
        self.assertEqual(fall_back.utcoffset(), timedelta(hours=-5))
        self.assertEqual(bg.decide(fall_back, bg.DailyState(), bg.Schedule()), "warn")

    def test_poll_delay_targets_the_next_event_and_is_bounded(self) -> None:
        schedule = bg.Schedule()
        state = bg.DailyState()
        self.assertAlmostEqual(
            bg.seconds_until_next_check(at(21, 54, 50), state, schedule, max_delay=3600),
            10.0,
        )
        self.assertEqual(
            bg.seconds_until_next_check(at(21, 0), state, schedule),
            bg.MAX_POLL_SECONDS,
        )
        state.warning_day = "2026-12-16"
        self.assertAlmostEqual(
            bg.seconds_until_next_check(at(21, 59, 59), state, schedule, max_delay=3600),
            1.0,
        )
        self.assertEqual(
            bg.seconds_until_next_check(at(22, 0), state, schedule), 0.01
        )
        self.assertEqual(
            bg.seconds_until_next_check(at(22, 30), bg.DailyState(warning_day="2026-12-16"), schedule),
            bg.MAX_POLL_SECONDS,
        )

    def test_status_next_events_reflect_due_actions_and_completed_days(self) -> None:
        schedule = bg.Schedule()
        next_warning, next_shutdown = bg.next_events(
            at(21, 56), bg.DailyState(), schedule
        )
        self.assertEqual(next_warning, at(21, 56))
        self.assertEqual(next_shutdown, at(22, 0))

        next_warning, next_shutdown = bg.next_events(
            at(21, 56), bg.DailyState(warning_day="2026-12-16"), schedule
        )
        self.assertEqual(next_warning, at(21, 55, day=17))
        self.assertEqual(next_shutdown, at(22, 0))

        next_warning, next_shutdown = bg.next_events(
            at(22, 5), bg.DailyState(warning_day="2026-12-16"), schedule
        )
        self.assertEqual(next_shutdown, at(22, 5))
        self.assertEqual(next_warning, at(21, 55, day=17))

        next_warning, next_shutdown = bg.next_events(
            at(22, 30), bg.DailyState(warning_day="2026-12-16"), schedule
        )
        self.assertEqual(next_warning, at(21, 55, day=17))
        self.assertEqual(next_shutdown, at(22, 0, day=17))


class StateStoreTests(unittest.TestCase):
    def test_missing_state_starts_clean(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = bg.StateStore(Path(directory) / "state.json")
            self.assertEqual(store.load(), bg.DailyState())

    def test_state_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            store = bg.StateStore(path)
            state = bg.DailyState(warning_day="2026-12-16", shutdown_day="2026-12-15")
            store.save(state)
            self.assertEqual(store.load(), state)
            self.assertFalse(path.with_name(path.name + ".tmp").exists())

    def test_corrupt_state_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertLogs(bg.logger, level="WARNING"):
                self.assertEqual(bg.StateStore(path).load(), bg.DailyState())


class ScheduleConfigTests(unittest.TestCase):
    def test_parse_hhmm_accepts_24_hour_and_friendly_times(self) -> None:
        self.assertEqual(bg.parse_hhmm("21:30"), datetime_time(21, 30))
        self.assertEqual(bg.parse_hhmm("9:05 PM"), datetime_time(21, 5))
        with self.assertRaises(ValueError):
            bg.parse_hhmm("25:99")

    def test_missing_config_uses_955_and_1000_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            schedule = bg.load_schedule(Path(directory))
            self.assertEqual(schedule.warning_time, datetime_time(21, 55))
            self.assertEqual(schedule.shutdown_time, datetime_time(22, 0))
            self.assertEqual(bg.load_config(Path(directory)).timezone, "local")

    def test_normalize_timezone_accepts_utc_offsets_and_iana_names(self) -> None:
        self.assertEqual(bg.normalize_timezone("local"), "local")
        self.assertEqual(bg.normalize_timezone("utc"), "UTC")
        self.assertEqual(bg.normalize_timezone("UTC+0"), "UTC")
        self.assertEqual(bg.normalize_timezone("UTC+5"), "UTC+05:00")
        self.assertEqual(bg.normalize_timezone("UTC+05:30"), "UTC+05:30")
        self.assertEqual(bg.normalize_timezone("GMT-4"), "UTC-04:00")
        self.assertEqual(bg.normalize_timezone("Asia/Shanghai"), "Asia/Shanghai")
        self.assertEqual(bg.normalize_timezone("America/New_York"), "America/New_York")
        for bad in ("", "Mars/Olympus", "UTC+25:00", "UTC+05:99"):
            with self.assertRaises(ValueError):
                bg.normalize_timezone(bad)

    def test_named_timezone_keeps_its_dst_rules(self) -> None:
        self.assertEqual(bg.local_now("UTC").utcoffset(), timedelta(0))
        self.assertEqual(
            bg.local_now("UTC+05:30").utcoffset(), timedelta(hours=5, minutes=30)
        )
        self.assertEqual(
            bg.local_now("UTC-04:00").utcoffset(), timedelta(hours=-4)
        )
        eastern = bg.timezone_info("America/New_York")
        self.assertEqual(
            datetime(2026, 1, 15, 12, tzinfo=eastern).utcoffset(),
            timedelta(hours=-5),
        )
        self.assertEqual(
            datetime(2026, 7, 15, 12, tzinfo=eastern).utcoffset(),
            timedelta(hours=-4),
        )

    def test_save_and_load_custom_schedule(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            schedule = bg.Schedule(datetime_time(21, 30), datetime_time(22, 15))
            path = bg.save_schedule(data_dir, schedule)
            self.assertTrue(path.exists())
            loaded = bg.load_schedule(data_dir)
            self.assertEqual(loaded.warning_time, datetime_time(21, 30))
            self.assertEqual(loaded.shutdown_time, datetime_time(22, 15))

    def test_invalid_config_falls_back_to_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            bg.config_path(data_dir).write_text(
                '{"warning_time": "23:00", "shutdown_time": "22:00"}',
                encoding="utf-8",
            )
            with self.assertLogs(bg.logger, level="WARNING"):
                schedule = bg.load_schedule(data_dir)
            self.assertEqual(schedule.warning_time, datetime_time(21, 55))
            self.assertEqual(schedule.shutdown_time, datetime_time(22, 0))

    def test_invalid_timezone_falls_back_to_local_without_losing_times(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            bg.config_path(data_dir).write_text(
                '{"warning_time": "21:20", "shutdown_time": "22:40", '
                '"timezone": "Mars/Olympus"}',
                encoding="utf-8",
            )
            with self.assertLogs(bg.logger, level="WARNING"):
                config = bg.load_config(data_dir)
            self.assertEqual(config.timezone, "local")
            self.assertEqual(config.schedule.warning_time, datetime_time(21, 20))
            self.assertEqual(config.schedule.shutdown_time, datetime_time(22, 40))

    def test_saving_times_preserves_the_saved_timezone(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            spec, _ = bg.save_timezone(data_dir, "UTC+05:30")
            self.assertEqual(spec, "UTC+05:30")
            bg.save_schedule(
                data_dir, bg.Schedule(datetime_time(21, 20), datetime_time(22, 40))
            )
            config = bg.load_config(data_dir)
            self.assertEqual(config.timezone, "UTC+05:30")
            self.assertEqual(config.schedule.warning_time, datetime_time(21, 20))

    def test_set_timezone_cli_saves_zone_and_clears_old_day_state(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            bg.StateStore(data_dir / "state.json").save(
                bg.DailyState(warning_day="2026-12-16")
            )
            with patch.dict(
                os.environ, {"BEDTIME_GUARDIAN_DATA_DIR": str(data_dir)}
            ):
                self.assertEqual(bg.main(["--set-timezone", "UTC+05:30"]), 0)
                self.assertEqual(bg.main(["--set-schedule", "21:20", "22:40"]), 0)
            config = bg.load_config(data_dir)
            self.assertEqual(config.timezone, "UTC+05:30")
            self.assertEqual(config.schedule.warning_time, datetime_time(21, 20))
            self.assertEqual(config.schedule.shutdown_time, datetime_time(22, 40))
            self.assertFalse((data_dir / "state.json").exists())

    def test_set_schedule_cli_saves_times_and_clears_old_day_state(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            bg.StateStore(data_dir / "state.json").save(
                bg.DailyState(warning_day="2026-12-16")
            )
            with patch.dict(
                os.environ, {"BEDTIME_GUARDIAN_DATA_DIR": str(data_dir)}
            ):
                self.assertEqual(
                    bg.main(["--set-schedule", "21:20", "22:40"]), 0
                )
            schedule = bg.load_schedule(data_dir)
            self.assertEqual(schedule.warning_time, datetime_time(21, 20))
            self.assertEqual(schedule.shutdown_time, datetime_time(22, 40))
            self.assertFalse((data_dir / "state.json").exists())


class ShutdownTests(unittest.TestCase):
    def test_shutdown_command_is_immediate_and_forced(self) -> None:
        command = bg.shutdown_command()
        self.assertTrue(Path(command[0]).name.lower() == "shutdown.exe")
        self.assertEqual(command[1:], ["/s", "/f", "/t", "0"])

    def test_successful_shutdown_command(self) -> None:
        runner = RecordingRunner(returncode=0)
        self.assertTrue(bg.initiate_shutdown(runner))
        self.assertEqual(len(runner.calls), 1)
        command, kwargs = runner.calls[0]
        self.assertEqual(command, bg.shutdown_command())
        self.assertEqual(kwargs["timeout"], 15)

    def test_failed_shutdown_command_is_reported(self) -> None:
        runner = RecordingRunner(returncode=1190)
        with self.assertLogs(bg.logger, level="ERROR"):
            self.assertFalse(bg.initiate_shutdown(runner))

    def test_runner_exception_is_contained(self) -> None:
        def broken(*_args: object, **_kwargs: object) -> None:
            raise OSError("no shutdown executable")

        with self.assertLogs(bg.logger, level="ERROR"):
            self.assertFalse(bg.initiate_shutdown(broken))


class CommandLineTests(unittest.TestCase):
    def test_launch_preview_flag_is_available(self) -> None:
        args = bg.build_parser().parse_args(["--launch-preview"])
        self.assertTrue(args.launch_preview)
        self.assertFalse(args.run)
        self.assertFalse(args.test_notification)


class DaemonTests(unittest.TestCase):
    def _run_daemon(
        self,
        times: list[datetime],
        *,
        state_path: Path,
        notifier: RecordingNotifier | None = None,
        runner: RecordingRunner | None = None,
    ) -> tuple[RecordingNotifier, RecordingRunner, list[float]]:
        notifier = notifier or RecordingNotifier()
        runner = runner or RecordingRunner()
        delays: list[float] = []
        daemon = bg.BedtimeDaemon(
            store=bg.StateStore(state_path),
            notifier=notifier,
            clock=SequenceClock(times),
            sleeper=delays.append,
            shutdown_runner=runner,
        )
        daemon.run(max_ticks=len(times))
        return notifier, runner, delays

    def test_warning_then_shutdown_flow(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            notifier, runner, delays = self._run_daemon(
                [at(21, 54, 59), at(21, 55), at(22, 0)], state_path=state_path
            )
            self.assertEqual(len(notifier.warnings), 1)
            self.assertEqual(notifier.warnings[0]["title"], "Bedtime in 5 minutes")
            self.assertEqual(notifier.warnings[0]["deadline_epoch"], at(22, 0).timestamp())
            self.assertIn("10:00 PM", str(notifier.warnings[0]["message"]))
            self.assertEqual(len(runner.calls), 1)
            self.assertEqual(runner.calls[0][0][1:], ["/s", "/f", "/t", "0"])
            state = bg.StateStore(state_path).load()
            self.assertEqual(state.warning_day, "2026-12-16")
            self.assertEqual(state.shutdown_day, "2026-12-16")
            self.assertEqual(len(delays), 2)

    def test_no_duplicate_warning_or_shutdown_if_loop_keeps_running(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            notifier, runner, _ = self._run_daemon(
                [at(21, 55), at(21, 55, 5), at(22, 0), at(22, 0, 1)],
                state_path=state_path,
            )
            self.assertEqual(len(notifier.warnings), 1)
            self.assertEqual(len(runner.calls), 1)

    def test_restart_after_warning_still_shuts_down_on_short_catch_up(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            bg.StateStore(state_path).save(bg.DailyState(warning_day="2026-12-16"))
            notifier, runner, _ = self._run_daemon(
                [at(22, 1)], state_path=state_path
            )
            self.assertEqual(notifier.warnings, [])
            self.assertEqual(len(runner.calls), 1)

    def test_fresh_start_missed_ten_pm_does_nothing_until_next_day(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            notifier, runner, _ = self._run_daemon(
                [at(22, 2)], state_path=state_path
            )
            self.assertEqual(notifier.warnings, [])
            self.assertEqual(runner.calls, [])
            self.assertEqual(bg.StateStore(state_path).load(), bg.DailyState())

    def test_late_login_warns_if_shutdown_has_not_arrived(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            notifier, runner, _ = self._run_daemon(
                [at(21, 58), at(22, 0)], state_path=state_path
            )
            self.assertEqual(notifier.warnings[0]["title"], "Bedtime in 2 minutes")
            self.assertEqual(len(runner.calls), 1)

    def test_failed_shutdown_notifies_user_and_records_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            with self.assertLogs(bg.logger, level="ERROR"):
                notifier, runner, _ = self._run_daemon(
                    [at(21, 55), at(22, 0)],
                    state_path=state_path,
                    runner=RecordingRunner(returncode=5),
                )
            self.assertEqual(len(runner.calls), 1)
            self.assertEqual(len(notifier.failures), 1)
            self.assertIn("Automatic shutdown failed", notifier.failures[0][0])
            self.assertEqual(
                bg.StateStore(state_path).load().shutdown_day, "2026-12-16"
            )

    def test_notifier_exception_does_not_stop_scheduler(self) -> None:
        class BrokenNotifier(RecordingNotifier):
            def send_warning(self, *_args: object, **_kwargs: object) -> None:
                raise RuntimeError("notification backend went away")

        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            with self.assertLogs(bg.logger, level="ERROR"):
                _, runner, _ = self._run_daemon(
                    [at(21, 55), at(22, 0)],
                    state_path=state_path,
                    notifier=BrokenNotifier(),
                )
            self.assertEqual(len(runner.calls), 1)


if __name__ == "__main__":
    unittest.main()
