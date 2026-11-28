"""Minute-resolution timeseries helpers (1 index = 1 simulated minute)."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np


def upsample_linear(values: list[float], *, target_len: int) -> list[float]:
    """Resample unequally spaced source series to `target_len` points."""
    if not values:
        return [0.0] * target_len
    if len(values) == target_len:
        return list(values)
    if len(values) == 1:
        return [float(values[0])] * target_len
    src_x = np.linspace(0.0, 1.0, len(values))
    dst_x = np.linspace(0.0, 1.0, target_len)
    out = np.interp(dst_x, src_x, np.asarray(values, dtype=float))
    return [float(v) for v in out]


def minute_timestamps(
    start: datetime,
    *,
    count: int,
    interval_minutes: int = 1,
) -> list[str]:
    return [(start + timedelta(minutes=i * interval_minutes)).isoformat(timespec="minutes") for i in range(count)]


def epw_hourly_to_minutes(hourly: list[float], *, minutes: int = 1440) -> list[float]:
    """Expand hourly EPW dry-bulb samples to one value per simulated minute."""
    if not hourly:
        return [0.0] * minutes
    per_hour = max(1, minutes // max(len(hourly), 1))
    out: list[float] = []
    for h in hourly:
        out.extend([float(h)] * per_hour)
    if len(out) < minutes:
        out.extend([out[-1]] * (minutes - len(out)))
    return out[:minutes]