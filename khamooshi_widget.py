"""ویجت ویندوز برای هشدار و خاموشی پیش از قطع برق."""
import json
import os
import subprocess
import tempfile
import time
from contextlib import suppress
from datetime import datetime

import tkinter as tk
from tkinter import messagebox

import outage_calendar
import scheduler
from outage_calendar import TEHRAN
from outage_input import parse_schedule


def tnow():
    """اکنون به وقت تهران."""
    return datetime.now(TEHRAN).replace(tzinfo=None)


APP_DIR = os.path.join(os.environ["LOCALAPPDATA"], "KhamooshiWidget")
CACHE_FILE = os.path.join(APP_DIR, "cache.json")
ALERT_WARN_MIN = 10 * 60           # هشدار ۱۰ دقیقه قبل

FA_DIGITS = "۰۱۲۳۴۵۶۷۸۹"


def fa(text):
    """اعداد لاتین را به فارسی تبدیل می‌کند."""
    return str(text).translate(str.maketrans("0123456789", FA_DIGITS))


def fmt_delta(secs):
    secs = max(0, int(secs))
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def pick_font():
    import tkinter.font as tkfont
    fams = tkfont.families()
    for name in ("Vazirmatn", "B Nazanin", "Tahoma"):
        if name in fams:
            return name
    return "Tahoma"


def read_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"ok": False, "error": None, "outages": [],
                "alerted": {}}


def load_cache():
    data = read_cache()
    try:
        return normalize_cache(data)
    except RuntimeError as error:
        return {**data, "ok": False, "error": str(error), "outages": []}


def normalize_cache(data):
    """زمان‌ها را از تاریخ و ساعت شمسی ثبت‌شده بازسازی می‌کند."""
    previous_alerts = data.get("alerted") or {}
    alerts = dict(previous_alerts)
    migrated_alerts = {}
    outages = []
    for outage in data.get("outages", []):
        try:
            start, end = outage_calendar.outage_times(outage["jalali"], outage["start"], outage["end"])
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            continue
        old_start = outage.get("start_dt")
        new_start = start.isoformat()
        if old_start and old_start != new_start:
            for flag in (":10m", ":5m", ":cancel"):
                old_key = old_start + flag
                if old_key in previous_alerts:
                    migrated_alerts[new_start + flag] = previous_alerts[old_key]
                    alerts.pop(old_key, None)
        outages.append({**outage, "start_dt": new_start, "end_dt": end.isoformat()})
    alerts.update(migrated_alerts)
    outages.sort(key=lambda outage: outage["start_dt"])
    if not outages and data.get("outages"):
        return {**data, "ok": False, "error": "هیچ تاریخ معتبری در برنامهٔ ذخیره‌شده نیست",
                "outages": []}
    return {**data, "outages": outages, "alerted": alerts}


def save_cache(data):
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                         dir=os.path.dirname(CACHE_FILE)) as f:
            temp_path = f.name
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(temp_path, CACHE_FILE)
        temp_path = None
    finally:
        if temp_path is not None:
            with suppress(OSError):
                os.unlink(temp_path)


WLOG_FILE = os.path.join(APP_DIR, "widget_log.txt")


def _wlog(msg):
    """لاگ محلی تصمیم‌گیری/خطاهای اپ (بدون هیچ تماسی با سرور) برای عیب‌یابی آتی."""
    try:
        with open(WLOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n")
    except Exception:
        pass


def sync_shutdown_tasks(data):
    return scheduler.sync_tasks(data["outages"] if data.get("auto_shutdown") else [])


def request_shutdown():
    """برای خاموش‌کردن عادی از ویندوز درخواست می‌کند."""
    try:
        subprocess.Popen(["shutdown", "/s", "/t", "0"],
                         creationflags=0x08000000)  # CREATE_NO_WINDOW
        return True
    except Exception:
        return False


class Widget:
    POKE_FILE = os.path.join(APP_DIR, ".poke")

    def __init__(self, root):
        self.root = root
        self.cache = load_cache()
        self._tray_action = None
        self._plain = False
        self.font = pick_font()
        self.tray = None

        root.title("برنامه خاموشی برق - همدان")
        root.configure(bg="#101418")
        root.resizable(True, True)
        root.minsize(430, 340)
        root.attributes("-topmost", True)

        self.build_ui()
        self.render_list()
        self.update_schedule_status()
        self.schedule_tick()
        self._start_tray()
        # بستن پنجره (✕) = فقط پنهان‌شود در سینی؛ خروج کامل فقط از منوی سینی
        root.protocol("WM_DELETE_WINDOW", self._hide_to_tray)

    def _hide_to_tray(self):
        self.root.withdraw()
        try:
            if self.tray is not None:
                self.tray.notify("ویژت در سینی سیستم است (آیکون ⚡). با کلیک دوباره باز می‌شود.", True)
        except Exception:
            pass

    # ---------- آیکون سینی سیستم ----------
    def _start_tray(self):
        try:
            import pystray
            from PIL import Image, ImageDraw
        except Exception as e:
            print("pystray/PIL not available:", e)
            return
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((2, 2, 62, 62), fill=(24, 34, 44, 255))
        # صاعقه
        d.polygon([(34, 8), (20, 36), (30, 36), (26, 56), (46, 26), (34, 26), (40, 8)],
                  fill=(244, 211, 94, 255))

        # IMPORTANT: pystray callbackها ممکن است در thread غیر-اصل اجرا شوند؛
        # tkinter فقط از thread اصلی قابل‌استفاده است. پس callback فقط یک پرچم می‌گذارد
        # و حلقهٔ tick (در thread اصلی) آن را پردازش می‌کند.
        self._tray_action = None

        def _act(kind):
            def cb(icon, item):
                self._tray_action = kind
            return cb

        # نکته: در pystray، کلیک راست منو را نشان می‌دهد؛ آیتم پیش‌فرض
        # «باز کردن برنامه» همان راه بازگشت است. دکمه‌های دیگر هم همین مسیرند.
        menu = pystray.Menu(
            pystray.MenuItem("باز کردن برنامه", _act("show"), default=True),
            pystray.MenuItem("ویرایش برنامه", _act("edit")),
            pystray.MenuItem("خاموش کردن کامپیوتر", _act("shutdown")),
            pystray.MenuItem("خروج از ویژت", _act("quit")),
        )
        try:
            self.tray = pystray.Icon("khamooshi", img, "برنامه خاموشی برق همدان", menu)
            self.tray.run_detached()
        except Exception as e:
            print("tray failed:", e)
            self.tray = None

    def _process_tray_action(self):
        """پردازش اقدام سینی، در thread اصلی (از داخل tick)."""
        kind = self._tray_action
        if not kind:
            return
        self._tray_action = None
        if kind == "show":
            self._show_window()
        elif kind == "edit":
            self.open_editor()
        elif kind == "shutdown":
            self.confirm_shutdown()
        elif kind == "quit":
            self.quit_app()

    def _show_window(self):
        # فقط پنجره را نشان می‌دهد — هیچ درخواستی به سرور نمی‌رود
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(1500, lambda: self.root.attributes("-topmost", self.btn_top.get()))

    def quit_app(self):
        """خروج کامل: توقف سینی + حذف قفل + پایان واقعی پروسه."""
        try:
            os.remove(os.path.join(APP_DIR, ".widget.lock"))
        except Exception:
            pass
        try:
            if self.tray is not None:
                self.tray.stop()
        except Exception:
            pass
        self.root.destroy()
        os._exit(0)

    # ---------- UI ----------
    def build_ui(self):
        c = "#101418"
        top = tk.Frame(self.root, bg="#161c22", padx=14, pady=10)
        top.pack(side="top", fill="x")
        tk.Label(top, text="⚡ برنامه خاموشی برق", font=(self.font, 13, "bold"),
                 bg="#161c22", fg="#e8eef4").pack(side="left")
        self.btn_top = tk.BooleanVar(value=True)
        tk.Checkbutton(top, text="همیشه روی بقیه", variable=self.btn_top,
                       command=self.toggle_topmost, bg="#161c22", fg="#9fb0c0",
                       activebackground="#161c22", activeforeground="#e8eef4",
                       font=(self.font, 9), selectcolor="#222b33").pack(side="right")

        # کارت اصلی: شمارش معکوس
        self.card = tk.Frame(self.root, bg="#1d242c", padx=18, pady=14)
        self.card.pack(fill="x", padx=12, pady=(10, 6))
        self.lbl_status = tk.Label(self.card, text="در حال بارگذاری ...",
                                   font=(self.font, 11), bg="#1d242c", fg="#9fb0c0",
                                   anchor="e")
        self.lbl_status.pack(fill="x")
        # شمارش معکوس: سه فیلد جدا تا ارقام فارسی جابه‌جا نشوند
        cf = tk.Frame(self.card, bg="#1d242c")
        cf.pack(fill="x", pady=(2, 2))
        self.count_box = cf
        self.l_h = self._count_label(cf, 0)
        self.c1 = self._count_label(cf, 1, text=":", size=26)
        self.l_m = self._count_label(cf, 2)
        self.c2 = self._count_label(cf, 3, text=":", size=26)
        self.l_s = self._count_label(cf, 4)
        self.lbl_sub = tk.Label(self.card, text="", font=(self.font, 11),
                                bg="#1d242c", fg="#c7d3de", anchor="center")
        self.lbl_sub.pack(fill="x")
        self.btn_alert = tk.Button(self.card, text="🔌 خاموش کردن کامپیوتر",
                                   font=(self.font, 11, "bold"),
                                   bg="#7a2727", fg="white", activebackground="#9c3434",
                                   command=self.confirm_shutdown, bd=0, padx=10, pady=6)
        self.btn_alert.pack(fill="x", pady=(8, 0))
        self.btn_alert.pack_forget()

        # دکمه بروزرسانی
        mid = tk.Frame(self.root, bg=c)
        mid.pack(fill="x", padx=12)
        self.btn_refresh = tk.Button(mid, text="ویرایش برنامه",
                                     font=(self.font, 10), bg="#2b6cb0", fg="white",
                                     activebackground="#3182ce", bd=0,
                                     padx=12, pady=5, command=self.open_editor)
        self.btn_refresh.pack(side="left")
        self.lbl_meta = tk.Label(mid, text="", font=(self.font, 9), bg=c, fg="#7d8fa1")
        self.lbl_meta.pack(side="right", pady=(2, 0))

        # لیست همه خاموشی‌ها
        tk.Label(self.root, text="برنامه کامل هفته:", font=(self.font, 10, "bold"),
                 bg=c, fg="#9fb0c0", anchor="e").pack(fill="x", padx=16, pady=(8, 2))
        self.listbox = tk.Listbox(self.root, font=(self.font, 10), bg="#161c22",
                                  fg="#e8eef4", selectbackground="#2b6cb0",
                                  relief="flat", height=6, bd=0, activestyle="none")
        self.listbox.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.listbox.bind("<Button-1>", lambda e: "break")
        self.listbox.config(state="disabled")

    def toggle_topmost(self):
        self.root.attributes("-topmost", self.btn_top.get())

    def _count_label(self, master, col, text="--", size=34):
        lab = tk.Label(master, text=text, font=(self.font, size, "bold"),
                       bg="#1d242c", fg="#f4d35e")
        lab.grid(row=0, column=col, padx=2)
        return lab

    def set_countdown(self, secs, color="#f4d35e"):
        if self._plain:
            self._plain_label.grid_forget()
            self._plain = False
        for w in (self.l_h, self.c1, self.l_m, self.c2, self.l_s):
            w.grid()
        secs = max(0, int(secs))
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        self.l_h.config(text=fa(f"{h:02d}"))
        self.l_m.config(text=fa(f"{m:02d}"))
        self.l_s.config(text=fa(f"{s:02d}"))
        for w in (self.l_h, self.l_m, self.l_s, self.c1, self.c2):
            w.config(fg=color)

    def clear_countdown(self, text, color="#7fcaa7"):
        for w in (self.l_h, self.c1, self.l_m, self.c2, self.l_s):
            w.grid_remove()
        if not self._plain:
            self._plain_label = tk.Label(self.count_box, text=text,
                                         font=(self.font, 15, "bold"),
                                         bg="#1d242c", fg=color)
            self._plain_label.grid(row=0, column=0, columnspan=5)
            self._plain = True
        else:
            self._plain_label.config(text=text, fg=color)

    # ---------- داده ----------
    def update_schedule_status(self):
        try:
            tasks = sync_shutdown_tasks(self.cache)
        except RuntimeError as error:
            _wlog(str(error))
            self.lbl_meta.config(text="خطا در زمان‌بندی ویندوز", fg="#ff6b6b")
            return
        self.lbl_meta.config(
            text=f"{fa(len(tasks))} خاموشی خودکار ثبت شده" if tasks else "خاموشی خودکار زمان‌بندی نشده",
            fg="#9fb0c0",
        )

    def open_editor(self):
        if getattr(self, "editor", None) is not None and self.editor.winfo_exists():
            self.editor.lift()
            return
        editor = self.editor = tk.Toplevel(self.root)
        editor.title("ویرایش برنامهٔ خاموشی")
        editor.transient(self.root)
        tk.Label(editor, text="پس از استعلام از برق من، هر بازه را در یک سطر بنویسید.").pack(padx=16, pady=(16, 4))
        tk.Label(editor, text="تاریخ شمسی، ساعت شروع و ساعت پایان با فاصله").pack(padx=16)
        tk.Label(editor, text="نمونهٔ قالب   ۱۴۰۶/۰۱/۰۱   ۱۴:۰۰   ۱۶:۰۰").pack(padx=16, pady=4)
        rows = tk.Text(editor, width=48, height=8)
        rows.pack(padx=16, pady=8)
        for item in self.cache.get("outages", []):
            rows.insert("end", f"{item['jalali']} {item['start']} {item['end']}\n")
        enabled = tk.BooleanVar(value=self.cache.get("auto_shutdown", False))
        tk.Checkbutton(editor, variable=enabled, text="خاموشی خودکار رایانه ۵ دقیقه پیش از قطع برق").pack(padx=16)

        def save():
            try:
                outages = parse_schedule(rows.get("1.0", "end"))
                cached = {**self.cache, "ok": True, "error": None, "outages": outages,
                          "auto_shutdown": enabled.get()}
                save_cache(cached)
            except (ValueError, RuntimeError, OSError) as error:
                messagebox.showerror("ذخیره نشد", str(error), parent=editor)
                return
            self.cache = cached
            self.render_list()
            self.update_schedule_status()
            editor.destroy()

        tk.Button(editor, text="ذخیرهٔ برنامه", command=save).pack(pady=12)
        rows.focus_set()

    def render_list(self):
        self.listbox.config(state="normal")
        self.listbox.delete(0, "end")
        outages = self.cache.get("outages", [])
        if not outages:
            err = self.cache.get("error")
            self.listbox.insert("end", "   برای شروع، برنامهٔ خاموشی را وارد کنید" + (f" - {err}" if err else ""))
        for o in outages:
            self.listbox.insert("end", f"   {fa(o['jalali'])}  از ساعت {fa(o['start'])} تا {fa(o['end'])}  ({o['status']})")
        self.listbox.config(state="disabled")

    # ---------- شمارش معکوس و هشدار ----------
    def schedule_tick(self):
        try:
            self.tick()
        except Exception as e:
            # هیچ خطای لحظه‌ای نباید کل ویژت را بکوبد؛ ولی خاموش هم بماند!
            # هر ۶۰ ثانیه یک‌بار در لاگ محلی ثبت می‌شود تا قابل‌پیگیری باشد.
            now = time.time()
            if now - getattr(self, "_last_tick_err_log", 0) > 60:
                self._last_tick_err_log = now
                _wlog(f"tick error: {type(e).__name__}: {e}")
        self.after_next_id = self.root.after(1000, self.schedule_tick)

    def _handle_poke(self):
        if os.path.exists(self.POKE_FILE):
            with suppress(OSError):
                os.remove(self.POKE_FILE)
            self._show_window()

    def next_outage(self):
        now = tnow()
        for o in self.cache.get("outages", []):
            try:
                st = datetime.fromisoformat(o["start_dt"])
                en = datetime.fromisoformat(o["end_dt"])
            except Exception:
                continue
            if st > now:
                return o, st, en
        return None

    def _set_tray_tooltip(self, text):
        """متن هاور آیکون سینی — هم‌زمان با شمارش معکوس به‌روز می‌شود."""
        try:
            if self.tray is not None:
                self.tray.title = text
        except Exception:
            pass

    def tick(self):
        self._process_tray_action()
        self._handle_poke()
        now = tnow()
        outages = self.cache.get("outages", [])
        if not outages:
            self.lbl_status.config(text="برنامه‌ای ثبت نشده" + (f" - {self.cache.get('error')}" if self.cache.get('error') else ""))
            self.clear_countdown("--:--:--", "#7d8fa1")
            self.lbl_sub.config(text="")
            self.btn_alert.pack_forget()
            self._set_tray_tooltip("برنامه خاموشی برق - برنامه‌ای ثبت نشده")
            return

        # در حال خاموشی؟
        for o in outages:
            try:
                st = datetime.fromisoformat(o["start_dt"])
                en = datetime.fromisoformat(o["end_dt"])
            except Exception:
                continue
            if st <= now < en:
                self.lbl_status.config(text="⚠️ بازهٔ برنامه‌ریزی‌شدهٔ قطعی", fg="#ff6b6b")
                self.clear_countdown(fa(o["jalali"]), "#ff6b6b")
                self.lbl_sub.config(text=f"پیش‌بینی روشن شدن: ساعت {fa(o['end'])}")
                self.btn_alert.pack_forget()
                self._set_tray_tooltip(f"⚠️ بازهٔ برنامه‌ریزی‌شدهٔ قطعی | روشن می‌شود: {fa(o['end'])}")
                return

        nxt = self.next_outage()
        if nxt is None:
            self.lbl_status.config(text="برنامه خاموشی آینده‌ای پیدا نشد", fg="#7fcaa7")
            self.clear_countdown("—", "#7fcaa7")
            self.lbl_sub.config(text="زمان‌های تازه را از بخش ویرایش برنامه وارد کنید")
            self.btn_alert.pack_forget()
            self._set_tray_tooltip("برنامه خاموشی آینده‌ای پیدا نشد")
            return

        o, st, en = nxt
        delta = (st - now).total_seconds()
        self.lbl_status.config(text=f"نزدیک‌ترین خاموشی: {fa(o['jalali'])}  از {fa(o['start'])} تا {fa(o['end'])}", fg="#9fb0c0")
        self.set_countdown(delta, "#f4d35e" if delta > ALERT_WARN_MIN else "#ff6b6b")
        self.lbl_sub.config(text=f"شروع تا {fa(fmt_delta(delta))} دیگر (وقت تهران)")
        if delta <= ALERT_WARN_MIN:
            self.btn_alert.pack(fill="x", pady=(8, 0))
        else:
            self.btn_alert.pack_forget()
        self._set_tray_tooltip(f"تا قطع برق: {fa(fmt_delta(delta))} | قطع: {fa(o['start'])} - روشن: {fa(o['end'])} | {fa(o['jalali'])}")

        self.check_alerts(o, st, now)

    def check_alerts(self, o, st, now):
        alerted = self.cache.setdefault("alerted", {})
        key = o["start_dt"] + ":10m"
        if 0 < (st - now).total_seconds() <= ALERT_WARN_MIN and not alerted.get(key):
            alerted[key] = True
            title = "هشدار قطعی برق"
            message = f"قطعی برای ساعت {fa(o['start'])} ثبت شده است. کارهای بازتان را ذخیره کنید."
            self.tray_notify(title, message)
            with suppress(OSError):
                save_cache(self.cache)

    def tray_notify(self, title, msg):
        try:
            if self.tray is not None:
                self.tray.notify(title, msg, True)
        except Exception:
            pass

    # ---------- خاموش کردن ----------
    def confirm_shutdown(self):
        if messagebox.askyesno("خاموش کردن",
                               "رایانه را همین حالا خاموش کنم؟",
                               icon="warning"):
            self.shutdown_pc()

    def shutdown_pc(self):
        if request_shutdown():
            self.lbl_sub.config(text="در حال خاموش شدن سیستم ...")
        else:
            messagebox.showerror("خطا", "خاموش کردن انجام نشد")


def _is_alive(pid):
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"],
                             capture_output=True, text=True, timeout=10)
        return str(pid) in out.stdout
    except Exception:
        return False


def _claim_lock():
    """
    قفل اتمیک: با O_CREAT|O_EXCL فایل قفل می‌سازد تا هیچ‌وقت دو نمونه «برنده» نباشند.
    اگر قفل متعلق به یک پروسهٔ مرده بود (کِرش قبلی)، پاکش و دوباره امتحان می‌کند.
    """
    lock_path = os.path.join(APP_DIR, ".widget.lock")
    for _ in range(3):
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return True
        except FileExistsError:
            # قفل وجود دارد — مالکش زنده است؟
            try:
                with open(lock_path, encoding="utf-8") as f:
                    pid = int(f.read().strip() or 0)
            except Exception:
                pid = 0
            if pid and _is_alive(pid):
                return False  # یک نمونه زنده هست
            # قفل کهنه (پروسه مرده) — پاکش و دوباره
            try:
                os.remove(lock_path)
            except Exception:
                time.sleep(0.3)
        except Exception:
            time.sleep(0.2)
    return False


def main():
    os.makedirs(APP_DIR, exist_ok=True)
    # فقط یک نمونه هم‌زمان؛ اگر باز باشد، با «poke» دادهٔش را تازه می‌کنیم
    if not _claim_lock():
        try:
            with open(os.path.join(APP_DIR, ".poke"), "w") as pf:
                pf.write(str(int(time.time())))
        except Exception:
            pass
        print("ویژت باز است — داده تازه شد.")
        return

    root = tk.Tk()
    app = Widget(root)
    root.mainloop()
    try:
        os.remove(os.path.join(APP_DIR, ".widget.lock"))
    except Exception:
        pass


if __name__ == "__main__":
    main()
