"""Replicates .NET's System.Globalization.Calendar.GetWeekOfYear(date,
CalendarWeekRule.FirstDay, firstDayOfWeek) — used by the source workflow
(InputEffect\\Input_Effect.xaml) via
CultureInfo.CurrentCulture.DateTimeFormat.{CalendarWeekRule,FirstDayOfWeek},
which for the ko-KR locale defaults to CalendarWeekRule.FirstDay with Sunday
as the first day of the week. This is NOT the same as ISO-8601 week
numbering (datetime.isocalendar()), which uses Monday-start / first-4-day-
week rules — do not substitute one for the other without confirming the
robot machine's actual locale (see docs/behavior_map.md §7 and §9).
"""
from __future__ import annotations

from datetime import date

SUNDAY = 0  # .NET System.DayOfWeek numbering: Sunday=0 ... Saturday=6


def _dotnet_day_of_week(d: date) -> int:
    # Python's date.weekday(): Monday=0 ... Sunday=6. Convert to .NET's Sunday=0 ... Saturday=6.
    return (d.weekday() + 1) % 7


def get_week_of_year(d: date, first_day_of_week: int = SUNDAY) -> int:
    """Week-of-year under CalendarWeekRule.FirstDay: week 1 starts on Jan 1
    itself (whatever weekday that is); week 2 starts on the next occurrence
    of `first_day_of_week` after Jan 1, and so on.
    """
    jan1 = date(d.year, 1, 1)
    jan1_dow = _dotnet_day_of_week(jan1)
    day_of_year = (d - jan1).days + 1  # 1-based, matches .NET's GetDayOfYear
    offset = (jan1_dow - first_day_of_week + 7) % 7
    return (day_of_year - 1 + offset) // 7 + 1
