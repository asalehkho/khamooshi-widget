"""فرم محلی اشتراک و برنامهٔ خاموشی."""

import re
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from outage_input import parse_schedule

BARGHEMAN_URL = "https://bargheman.com/"
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def normalize_bill(value):
    bill = value.strip().translate(DIGITS)
    if bill and not re.fullmatch(r"[0-9]{6,13}", bill):
        raise ValueError("شناسهٔ قبض باید ۶ تا ۱۳ رقم باشد.")
    return bill


class OutageEditor(tk.Toplevel):
    def __init__(self, parent, data, on_save):
        super().__init__(parent)
        self.title("خاموشی | اطلاعات اشتراک و برنامه")
        self.transient(parent)
        self.resizable(False, False)
        self.on_save = on_save
        self.city = tk.StringVar(value=data.get("city", ""))
        self.bill = tk.StringVar(value=data.get("bill_id", ""))
        self.enabled = tk.BooleanVar(value=data.get("auto_shutdown", False))
        self.original_profile = (self.city.get(), self.bill.get())
        self.entries = [tk.StringVar() for _ in range(3)]
        self.outages = list(data.get("outages", []))
        self.selected = None
        self.note = tk.StringVar()
        self.build()
        self.render()
        self.city.trace_add("write", self.profile_changed)
        self.bill.trace_add("write", self.profile_changed)

    def build(self):
        panel = ttk.Frame(self, padding=16)
        panel.pack(fill="both", expand=True)
        profile = ttk.LabelFrame(panel, text="اشتراک برق", padding=10)
        profile.pack(fill="x")
        for row, name, variable, mask in (
            (0, "شهر یا منطقه", self.city, ""),
            (1, "شناسهٔ قبض (اختیاری)", self.bill, "•"),
        ):
            ttk.Label(profile, text=name).grid(row=row, column=1, sticky="e", padx=(8, 0), pady=4)
            field = ttk.Entry(profile, textvariable=variable, justify="right", show=mask)
            field.grid(row=row, column=0, sticky="ew", pady=4)
            if row == 0:
                field.focus_set()
        profile.columnconfigure(0, weight=1)
        links = ttk.Frame(profile)
        links.grid(row=2, column=0, columnspan=2, sticky="e", pady=(6, 0))
        ttk.Button(links, text="کپی شناسه", command=self.copy_bill).pack(side="right", padx=(6, 0))
        ttk.Button(links, text="بازکردن درگاه سراسری برق من", command=self.open_portal).pack(side="right")

        schedule = ttk.LabelFrame(panel, text="بازه‌های خاموشی به وقت تهران", padding=10)
        schedule.pack(fill="x", pady=(12, 0))
        fields = ttk.Frame(schedule)
        fields.pack(fill="x")
        for name, variable, width in zip(
            ("تاریخ شمسی", "ساعت شروع", "ساعت پایان"), self.entries, (16, 12, 12)
        ):
            field = ttk.Frame(fields)
            field.pack(side="right", padx=(8, 0))
            ttk.Label(field, text=name).pack(anchor="e")
            ttk.Entry(field, textvariable=variable, width=width, justify="center").pack(pady=(3, 5))
        ttk.Label(schedule, text="نمونهٔ تاریخ ۱۴۰۶/۰۱/۰۱ و ساعت ۱۴:۰۰").pack(anchor="e")
        buttons = ttk.Frame(schedule)
        buttons.pack(fill="x", pady=6)
        self.update_button = ttk.Button(buttons, text="افزودن بازه", command=self.apply_row)
        self.update_button.pack(side="right", padx=(6, 0))
        ttk.Button(buttons, text="ورود بازهٔ تازه", command=self.clear_fields).pack(side="right", padx=(6, 0))
        self.remove_button = ttk.Button(buttons, text="حذف انتخاب‌شده", command=self.remove_row)
        self.remove_button.pack(side="right")
        self.rows = tk.Listbox(schedule, height=4, exportselection=False, activestyle="none")
        self.rows.pack(fill="x")
        self.rows.bind("<<ListboxSelect>>", self.select_row)

        ttk.Checkbutton(panel, text="خاموشی خودکار رایانه ۵ دقیقه پیش از قطعی",
                        variable=self.enabled).pack(anchor="e", pady=(12, 0))
        ttk.Label(panel, textvariable=self.note, wraplength=410, anchor="e",
                  justify="right").pack(fill="x", pady=6)
        ttk.Button(panel, text="ذخیرهٔ تغییرات", command=self.save).pack(side="right")
        ttk.Button(panel, text="انصراف", command=self.destroy).pack(side="right", padx=8)

    def profile_changed(self, *_):
        if self.enabled.get() and (self.city.get(), self.bill.get()) != self.original_profile:
            self.enabled.set(False)
            self.note.set("اشتراک تغییر کرد. بازه‌ها را بازبینی کنید و در صورت نیاز خاموشی خودکار را روشن کنید.")

    def copy_bill(self):
        try:
            bill = normalize_bill(self.bill.get())
            if not bill:
                raise ValueError("ابتدا شناسهٔ قبض را وارد کنید.")
        except ValueError as error:
            self.note.set(str(error))
            return
        self.clipboard_clear()
        self.clipboard_append(bill)
        self.note.set("شناسه کپی شد. می‌توانید آن را در درگاه برق من وارد کنید.")

    def open_portal(self):
        if not webbrowser.open_new_tab(BARGHEMAN_URL):
            self.note.set("درگاه در مرورگر باز نشد. نشانی bargheman.com را باز کنید.")

    def render(self):
        self.rows.delete(0, "end")
        for row in self.outages:
            self.rows.insert("end", f"{row['jalali']}  │  {row['start'][:5]} – {row['end'][:5]}")
        self.clear_fields()

    def clear_fields(self):
        self.selected = None
        self.rows.selection_clear(0, "end")
        for field in self.entries:
            field.set("")
        self.update_button.config(text="افزودن بازه")
        self.remove_button.state(["disabled"])

    def select_row(self, _event=None):
        selection = self.rows.curselection()
        if not selection:
            return
        self.selected = selection[0]
        row = self.outages[self.selected]
        for field, key in zip(self.entries, ("jalali", "start", "end")):
            value = row[key]
            field.set(value[:-3] if key != "jalali" and value.endswith(":00") else value)
        self.update_button.config(text="اعمال ویرایش بازه")
        self.remove_button.state(["!disabled"])

    def remove_row(self):
        if self.selected is not None:
            self.outages.pop(self.selected)
            self.note.set("")
            self.render()

    def rows_with_changes(self):
        if not any(field.get().strip() for field in self.entries):
            if self.selected is None:
                return self.outages
            raise ValueError("برای حذف بازه از دکمهٔ حذف استفاده کنید.")
        lines = [f"{row['jalali']} {row['start']} {row['end']}" for row in self.outages]
        line = " ".join(field.get().strip() for field in self.entries)
        if self.selected is None:
            lines.append(line)
        else:
            lines[self.selected] = line
        return parse_schedule("\n".join(lines))

    def apply_row(self):
        try:
            self.outages = self.rows_with_changes()
        except (ValueError, RuntimeError) as error:
            self.note.set(str(error))
            return
        self.note.set("")
        self.render()

    def save(self):
        try:
            self.on_save(
                self.city.get().strip(), normalize_bill(self.bill.get()),
                self.rows_with_changes(), self.enabled.get(),
            )
        except (ValueError, RuntimeError, OSError) as error:
            messagebox.showerror("ذخیره نشد", str(error), parent=self)
            return
        self.destroy()
