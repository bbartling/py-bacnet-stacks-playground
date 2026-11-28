"""Validate minimal EPW header layout for bundled / custom weather files."""

from __future__ import annotations

from pathlib import Path


class EpwValidationError(ValueError):
    pass


def validate_epw_file(path: Path | str) -> dict[str, int | str]:
    """Raise EpwValidationError if header or row count is inconsistent."""
    path = Path(path)
    if not path.is_file():
        raise EpwValidationError(f"EPW not found: {path}")
    lines = [ln.rstrip() for ln in path.read_text(encoding="utf-8", errors="replace").splitlines()]
    if len(lines) < 8:
        raise EpwValidationError(f"EPW needs 8 header lines, got {len(lines)}")
    for i, key in enumerate(
        (
            "LOCATION",
            "DESIGN CONDITIONS",
            "TYPICAL/EXTREME PERIODS",
            "GROUND TEMPERATURES",
            "HOLIDAYS/DAYLIGHT SAVINGS",
            "COMMENTS 1",
            "COMMENTS 2",
            "DATA PERIODS",
        )
    ):
        if not lines[i].startswith(key):
            raise EpwValidationError(f"line {i + 1}: expected {key}, got {lines[i][:40]!r}")
    loc = lines[0].split(",")
    if len(loc) < 10:
        raise EpwValidationError(f"LOCATION needs ≥10 fields, got {len(loc)}")
    if not loc[1].strip():
        raise EpwValidationError("LOCATION city name is empty")
    dp = lines[7].split(",")
    if dp[0].strip() != "DATA PERIODS":
        raise EpwValidationError("missing DATA PERIODS row")
    try:
        n_periods = int(dp[1].strip())
    except ValueError as e:
        raise EpwValidationError(f"DATA PERIODS period count invalid: {dp[1]!r}") from e
    if n_periods < 1:
        raise EpwValidationError("DATA PERIODS period count must be ≥1")
    expected_fields = 3 + 4 * n_periods
    if len(dp) != expected_fields:
        raise EpwValidationError(
            f"DATA PERIODS field count {len(dp)} != 3+4*{n_periods}={expected_fields}: {lines[7]!r}"
        )
    data_rows = [ln for ln in lines[8:] if ln.strip()]
    expected_hours = 24 * n_periods
    if len(data_rows) != expected_hours:
        raise EpwValidationError(
            f"hourly row count {len(data_rows)} != 24*{n_periods}={expected_hours} for declared periods"
        )
    return {
        "path": str(path),
        "periods": n_periods,
        "hourly_rows": len(data_rows),
        "location": loc[1].strip(),
    }