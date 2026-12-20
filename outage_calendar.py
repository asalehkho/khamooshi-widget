import os
import subprocess
from datetime import date, datetime, time as dtime, timedelta, timezone
from functools import lru_cache
from operator import index
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

WINDOWS_POWERSHELL = os.path.join(os.environ["SystemRoot"], "System32",
                                  "WindowsPowerShell", "v1.0", "powershell.exe")

try:
    TEHRAN = ZoneInfo("Asia/Tehran")
except ZoneInfoNotFoundError:
    TEHRAN = timezone(timedelta(hours=3, minutes=30))

@lru_cache(maxsize=4)
def _persian_year(year):
    """آغاز سال و طول ماه‌ها از تقویم شمسی ویندوز، یک‌بار برای هر سال."""
    year = index(year)
    script = (
        "$ErrorActionPreference = 'Stop'\n"
        "$calendar = [Globalization.PersianCalendar]::new()\n"
        f"$calendar.ToDateTime({year},1,1,0,0,0,0).ToString('yyyy-MM-dd', "
        "[Globalization.CultureInfo]::InvariantCulture)\n"
        f"1..12 | ForEach-Object {{ $calendar.GetDaysInMonth({year}, $_) }}"
    )
    try:
        result = subprocess.run(
            [WINDOWS_POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script],
            check=True, capture_output=True, text=True, timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        first_day, *month_lines = result.stdout.splitlines()
        month_days = tuple(map(int, month_lines))
        if len(month_days) != 12:
            raise ValueError("Persian calendar returned an incomplete year")
        return date.fromisoformat(first_day), month_days
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise RuntimeError(f"خواندن تقویم شمسی ویندوز برای سال {year} ممکن نشد") from exc


def jalali_to_gregorian(y: int, m: int, d: int):
    """تاریخ شمسی معتبر را به تاریخ میلادی تبدیل می‌کند."""
    if not 1 <= y < 9378 or not 1 <= m <= 12 or d < 1:
        raise ValueError(f"تاریخ شمسی نامعتبر: {y}/{m}/{d}")
    first_day, month_days = _persian_year(y)
    if d > month_days[m - 1]:
        raise ValueError(f"تاریخ شمسی نامعتبر: {y}/{m}/{d}")
    return first_day + timedelta(days=sum(month_days[:m - 1]) + d - 1)


def datetime_from_jalali(y, mo, dd, hhmmss):
    h, m, sec = (int(x) for x in hhmmss.split(":"))
    gdate = jalali_to_gregorian(y, mo, dd)
    return datetime.combine(gdate, dtime(h, m, sec))


def outage_times(jalali, start, end):
    year, month, day = map(int, jalali.split("/"))
    start_dt = datetime_from_jalali(year, month, day, start)
    end_dt = datetime_from_jalali(year, month, day, end)
    if end_dt < start_dt:
        end_dt += timedelta(days=1)
    return start_dt, end_dt
