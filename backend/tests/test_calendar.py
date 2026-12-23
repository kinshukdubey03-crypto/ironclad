"""Schedule validation and tick calculation."""

from __future__ import annotations

from datetime import datetime

import pytest

from ironclad.scheduling.calendar import (
    ScheduleError,
    expr_for,
    next_run,
    previous_run,
    validate_schedule,
)


def test_simple_kinds() -> None:
    assert validate_schedule("hourly", None) == "hourly"
    assert validate_schedule("daily", "") == "daily"
    assert validate_schedule("weekly", "weekly") == "weekly"
    assert validate_schedule("manual", None) is None
    with pytest.raises(ScheduleError):
        validate_schedule("daily", "*-*-* 03:00:00")
    with pytest.raises(ScheduleError):
        validate_schedule("fortnightly", None)


def test_custom_expression_grammar() -> None:
    assert validate_schedule("custom", "*-*-* 02:30:00") == "*-*-* 02:30:00"
    assert validate_schedule("custom", "Mon..Fri *-*-* 06:00:00") == "Mon..Fri *-*-* 06:00:00"
    for bad in ["$(rm -rf /)", "*-*-*; reboot", "a" * 200, ""]:
        with pytest.raises(ScheduleError):
            validate_schedule("custom", bad)


def test_next_and_previous_run() -> None:
    after = datetime(2026, 12, 23, 10, 15)
    assert next_run("daily", None, after) == datetime(2026, 12, 24, 0, 0)
    assert next_run("hourly", None, after) == datetime(2026, 12, 23, 11, 0)
    assert previous_run("daily", None, after) == datetime(2026, 12, 23, 0, 0)
    assert next_run("manual", None, after) is None


def test_expr_for() -> None:
    assert expr_for("manual", None) == ""
    assert expr_for("daily", None) == "daily"
    assert expr_for("custom", "*-*-* 01:00:00") == "*-*-* 01:00:00"
