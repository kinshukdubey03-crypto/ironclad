"""Retention policy validation rules."""

from __future__ import annotations

import pytest

from ironclad.services.retention import RetentionError, validate_policy, zero_keep


def test_valid_policy_normalised() -> None:
    policy = validate_policy({"keep_last": 5, "keep_daily": 7, "keep_within": "30d"})
    assert policy["keep_last"] == 5
    assert policy["keep_daily"] == 7
    assert policy["keep_within"] == "30d"
    assert not zero_keep(policy)


def test_zero_keep_detected() -> None:
    assert zero_keep({})
    assert zero_keep({"keep_last": 0})


def test_negative_and_bool_rejected() -> None:
    with pytest.raises(RetentionError):
        validate_policy({"keep_last": -1})
    with pytest.raises(RetentionError):
        validate_policy({"keep_last": True})
    with pytest.raises(RetentionError):
        validate_policy({"keep_last": "5"})


def test_weeks_and_unknown_keys_rejected() -> None:
    with pytest.raises(RetentionError):
        validate_policy({"keep_within": "7w"})
    with pytest.raises(RetentionError):
        validate_policy({"keep_forever": 1})
    with pytest.raises(RetentionError):
        validate_policy({"keep_within": "soon"})


def test_bad_duration_rejected() -> None:
    with pytest.raises(RetentionError):
        validate_policy({"keep_within": "30 days"})
    with pytest.raises(RetentionError):
        validate_policy({"keep_within": "-2d"})
