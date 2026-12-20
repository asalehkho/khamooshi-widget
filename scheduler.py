"""زمان‌بندی خاموشی عادی ویندوز برای بازه‌های ثبت‌شده."""
import csv
import subprocess
from datetime import datetime, timedelta, timezone

from outage_calendar import TEHRAN, WINDOWS_POWERSHELL

TASK_PREFIX = "KhamooshiWidget_Public_"
SHUTDOWN_LEAD_SECONDS = 5 * 60  # ۵ دقیقه قبل از شروع خاموشی


def _run(args, program="schtasks"):
    try:
        r = subprocess.run([program] + args, capture_output=True, text=True,
                           errors="replace", timeout=20,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        return r.returncode == 0, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return False, str(e)


def _existing_tasks():
    ok, output = _run(["/query", "/FO", "CSV", "/NH"])
    if not ok:
        raise RuntimeError(output.strip())
    names = (row[0].removeprefix("\\") for row in csv.reader(output.splitlines()) if row)
    return {name for name in names if name.startswith(TASK_PREFIX) and "\\" not in name}


def _create_task(name, trigger_at):
    start = trigger_at.isoformat()
    script = (
        "$ErrorActionPreference = 'Stop'; "
        "$action = New-ScheduledTaskAction -Execute 'shutdown.exe' -Argument '/s /t 0'; "
        f"$time = [DateTimeOffset]::Parse('{start}', [Globalization.CultureInfo]::InvariantCulture); "
        "$trigger = New-ScheduledTaskTrigger -Once -At $time.LocalDateTime; "
        f"$trigger.StartBoundary = '{start}'; "
        "$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name; "
        "$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive; "
        "$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries; "
        f"Register-ScheduledTask -TaskName '{name}' -Action $action -Trigger $trigger "
        "-Principal $principal -Settings $settings -Force | Out-Null"
    )
    return _run(["-NoProfile", "-NonInteractive", "-Command", script], WINDOWS_POWERSHELL)


def sync_tasks(outages, alerted=None):
    """
    outages: لیست از برنامه (با start_dt به ISO، که مقدارش «ساعت به وقت تهران» است)
    برای هر خاموشیِ آینده، تخته‌برگی یک‌بار مصرف می‌سازد که `shutdown /s /t 0`
    اجرا می‌کند. چون schtasks با ساعت محلی سیستم کار می‌کند، لحظهٔ شروع (به UTC) را
    به ساعت محلی سیستم تبدیل می‌کنیم — مستقل از اینکه timezone سیستم تهران باشد یا نه.
    """
    now = datetime.now(timezone.utc)
    alerted = alerted or {}
    wanted = {}
    for o in outages:
        try:
            start_key = o["start_dt"]
            st_tehran = datetime.fromisoformat(start_key).replace(tzinfo=TEHRAN)
        except (KeyError, ValueError, TypeError):
            continue
        if alerted.get(start_key + ":cancel") or alerted.get(start_key + ":5m"):
            continue
        fire_at = st_tehran.astimezone(timezone.utc) - timedelta(seconds=SHUTDOWN_LEAD_SECONDS)
        fire_local = fire_at.astimezone()
        if fire_local <= now:
            continue
        name = TASK_PREFIX + st_tehran.strftime("%Y%m%d_%H%M%S")
        wanted[name] = fire_local

    existing = _existing_tasks()
    errors = []
    for name in sorted(existing):
        ok, output = _run(["/delete", "/tn", name, "/f"])
        if not ok:
            errors.append(f"{name}: {output.strip()}")

    for name, st in wanted.items():
        ok, out = _create_task(name, st)
        if not ok:
            errors.append(f"{name}: {out.strip()}")
    if errors:
        raise RuntimeError(" | ".join(errors))
    return list(wanted.keys())
