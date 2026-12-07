"""Turn pure driving time into wall-clock time, with simplified FMCSA hours-of-service breaks.

Rules used (property-carrying driver, simplified):
  * a 30-minute break once 8 hours of driving have accumulated in a shift
  * at most 11 hours of driving per shift, then a 10-hour off-duty rest

Without these, a 1,000-mile trip would "arrive" ~10 hours too early and the weather lookup
for later checkpoints would be for the wrong time. Can be switched off per request.
"""

from __future__ import annotations

HOUR = 3600.0
SHIFT_DRIVE = 11 * HOUR
BREAK_AFTER = 8 * HOUR
BREAK_LEN = 0.5 * HOUR
REST_LEN = 10 * HOUR


def elapsed_seconds(drive_s: float, hos: bool = True) -> float:
    """Wall-clock seconds after departure when `drive_s` of driving has been done."""
    if not hos or drive_s <= 0:
        return max(drive_s, 0.0)
    full_shifts = int(drive_s // SHIFT_DRIVE)
    rem = drive_s - full_shifts * SHIFT_DRIVE
    if rem == 0 and full_shifts > 0:
        # Arriving exactly at the end of a shift: no rest needed after the final shift.
        full_shifts -= 1
        rem = SHIFT_DRIVE
    elapsed = full_shifts * (SHIFT_DRIVE + BREAK_LEN + REST_LEN)
    elapsed += rem + (BREAK_LEN if rem > BREAK_AFTER else 0.0)
    return elapsed


def stops(total_drive_s: float, hos: bool = True) -> list[dict]:
    """Breaks and rests taken before arrival, as driving-time offsets."""
    if not hos:
        return []
    out = []
    shift_start = 0.0
    while shift_start < total_drive_s:
        brk = shift_start + BREAK_AFTER
        end = shift_start + SHIFT_DRIVE
        if brk < total_drive_s:
            out.append({"type": "break", "drive_s": brk, "duration_s": BREAK_LEN})
        if end < total_drive_s:
            out.append({"type": "rest", "drive_s": end, "duration_s": REST_LEN})
        shift_start = end
    return out
