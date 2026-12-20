import re
from datetime import time

from outage_calendar import outage_times


def parse_schedule(text):
    """هر سطر را به یک بازهٔ شمسی به وقت تهران تبدیل می‌کند."""
    outages = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        parts = line.split()
        try:
            jalali, start, end = parts
            if not re.fullmatch(r"\d{4}/\d{1,2}/\d{1,2}", jalali):
                raise ValueError
            year, month, day = map(int, jalali.split("/"))
            jalali = f"{year:04d}/{month:02d}/{day:02d}"
            start = _clock(start)
            end = _clock(end)
            if start == end:
                raise ValueError
            start_dt, end_dt = outage_times(jalali, start, end)
        except ValueError as error:
            raise ValueError(f"سطر {line_no} معتبر نیست. تاریخ، ساعت شروع و ساعت پایان را بررسی کنید.") from error
        outages.append({"jalali": jalali, "start": start, "end": end,
                        "start_dt": start_dt.isoformat(), "end_dt": end_dt.isoformat(),
                        "status": "خاموشی"})
    outages.sort(key=lambda item: item["start_dt"])
    for earlier, later in zip(outages, outages[1:]):
        if later["start_dt"] < earlier["end_dt"]:
            raise ValueError("بازه‌ها هم‌پوشانی دارند. لطفاً آن‌ها را بررسی کنید.")
    return outages


def _clock(value):
    if not re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", value):
        raise ValueError
    return time(*map(int, value.split(":"))).isoformat()
