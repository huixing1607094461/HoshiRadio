"""Month layout and fixed study-time bands shared by the heatmap and its legend."""
from bisect import bisect_right
from calendar import monthrange
from datetime import date


_MINUTES = (5, 10, 20, 30, 45, 60)
_SECONDS = tuple(m * 60 for m in _MINUTES)
LABELS = ('无时长', '<5', *(f'{m}+' for m in _MINUTES))
COLORS = ('#f0f1f7', '#efe3ff', '#d2dbff', '#a7def8',
          '#96e2b8', '#fac85d', '#ffb47c', '#ff93a9')


def month_bounds(day: date) -> tuple[date, date]:
    first = date(day.year, day.month, 1)
    return first, first.replace(day=monthrange(day.year, day.month)[1])


def month_cells(day: date) -> tuple[date | None, ...]:
    """Six Monday-first weeks, with blanks outside the selected month."""
    first, last = month_bounds(day)
    start = 1 - first.weekday()
    return tuple(first.replace(day=n) if 1 <= n <= last.day else None
                 for n in range(start, start + 42))


def level(seconds: float | None) -> int:
    """A rating alone counts toward the streak without adding a duration color."""
    if seconds is None or not 0 < seconds < float('inf'):
        return 0
    return 1 + bisect_right(_SECONDS, seconds)
