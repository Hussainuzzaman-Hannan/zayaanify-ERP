import sys
import io
import os
import time
import sqlite3
import threading
import subprocess
import requests
from datetime import date
# .exe (windowed) mode-এ stdout থাকে না, তাই আগে check করতে হবে
if sys.stdout is not None and hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
if sys.stderr is not None and hasattr(sys.stderr, 'buffer'):
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

import customtkinter as ctk
from tkinter import ttk, messagebox
import tkinter as tk
from fpdf import FPDF
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from tkcalendar import DateEntry
import hashlib

def hash_password(pw):
    """SHA-256 দিয়ে পাসওয়ার্ড হ্যাশ করুন"""
    return hashlib.sha256(pw.encode()).hexdigest()
from secure_license import SecureLicenseManager
license_manager = SecureLicenseManager()
DEVELOPMENT_MODE = os.path.exists("dev_mode.skip")

def check_license():
    """অ্যাপ চালুর সময় লাইসেন্স চেক করুন"""
    if DEVELOPMENT_MODE:
        return True, "Development Mode", None
    
    is_valid, message, data = license_manager.verify_license()
    return is_valid, message, data

def resource_path(relative_path):
    """গেট অ্যাবসোলিউট পাথ টু রিসোর্স"""
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)


def safe_db_operation(func):
    """ডাটাবেজ অপারেশনের জন্য রিট্রাই মেকানিজম"""
    def wrapper(*args, **kwargs):
        max_retries = 3
        for attempt in range(max_retries):
            try:
                return func(*args, **kwargs)
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep(0.5)  # ০.৫ সেকেন্ড অপেক্ষা
                    continue
                else:
                    raise e
    return wrapper

# --- ৯ নম্বর লাইন থেকে শুরু ---
def get_db_path():
    if getattr(sys, 'frozen', False):
        # .exe ফোল্ডারের ভেতরে ডাটাবেজ খুঁজবে
        return os.path.join(os.path.dirname(sys.executable), "zayaanify.db")
    else:
        # ডেভেলপমেন্ট মুডে (VS Code-এ) সরাসরি ফাইলটি খুঁজবে
        return "zayaanify.db"

# এই ভেরিয়েবলটি এখন আপনার পুরো প্রোজেক্টে ব্যবহার করতে পারবেন
DB_PATH = get_db_path()

def get_reports_dir():
    """exe এবং dev উভয় mode-এ সঠিক Reports ফোল্ডার path দেয়"""
    if getattr(sys, 'frozen', False):
        # .exe mode - exe ফাইলের পাশে Reports ফোল্ডার
        base = os.path.dirname(sys.executable)
    else:
        # Development mode - .py ফাইলের পাশে Reports ফোল্ডার
        base = os.path.dirname(os.path.abspath(__file__))
    reports = os.path.join(base, "Reports")
    os.makedirs(reports, exist_ok=True)
    return reports

# --- ১. ডাটাবেস ও ফোল্ডার সেটআপ (সম্পূর্ণ ফিক্সড) ---
def init_setup():
    # timeout যোগ করা হলো (৫ সেকেন্ড)
    conn = sqlite3.connect(DB_PATH, timeout=5)
    cursor = conn.cursor()
    
    # স্টুডেন্ট টেবিল (৯টি কলামসহ)
    cursor.execute("""CREATE TABLE IF NOT EXISTS students (
        id TEXT PRIMARY KEY, name TEXT, class TEXT, status TEXT, 
        father TEXT, mother TEXT, phone TEXT, address TEXT, join_date TEXT)""")
    
    # স্কুল/কোচিং ব্র্যান্ডিং টেবিল
    cursor.execute("CREATE TABLE IF NOT EXISTS school_info (id INTEGER PRIMARY KEY, name TEXT, address TEXT, contact TEXT)")
    cursor.execute("SELECT COUNT(*) FROM school_info")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO school_info VALUES (1, 'Zayaanify Coaching', 'Dhaka, Bangladesh', '01XXXXXXXXX')")
    
    # অন্যান্য টেবিল (স্টাফ, ফিন্যান্স, এটেনডেন্স)
    cursor.execute("CREATE TABLE IF NOT EXISTS staff (id TEXT PRIMARY KEY, name TEXT, role TEXT, salary REAL)")
    
    # ✅ finance টেবিল আপডেট করা হয়েছে - months এবং category কলাম যোগ করা হয়েছে
    cursor.execute("""CREATE TABLE IF NOT EXISTS finance (
        id INTEGER PRIMARY KEY AUTOINCREMENT, 
        student_id TEXT, 
        amount REAL, 
        date TEXT, 
        type TEXT,
        category TEXT DEFAULT 'Fee',
        months TEXT DEFAULT ''
    )""")
    
    cursor.execute("CREATE TABLE IF NOT EXISTS salary_payments (id INTEGER PRIMARY KEY AUTOINCREMENT, staff_id TEXT, amount REAL, month TEXT, date TEXT)")
    cursor.execute("CREATE TABLE IF NOT EXISTS other_expenses (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, amount REAL, date TEXT, category TEXT DEFAULT 'General')")
    cursor.execute("CREATE TABLE IF NOT EXISTS attendance (student_id TEXT, date TEXT, status TEXT, PRIMARY KEY (student_id, date))")
    
    # --- ইউজার টেবিল তৈরি ---
    cursor.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password TEXT, role TEXT)")
    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        # ডিফল্ট অ্যাডমিন এবং অপারেটর তৈরি
        cursor.execute("INSERT INTO users VALUES ('admin', ?, 'Admin')", (hash_password('1234'),))
        cursor.execute("INSERT INTO users VALUES ('operator', ?, 'Operator')", (hash_password('5678'),))
    
    # ✅ পুরোনো finance টেবিলে যদি months কলাম না থাকে, তাহলে যোগ করুন
    cursor.execute("PRAGMA table_info(finance)")
    existing_columns = [col[1] for col in cursor.fetchall()]
    
    if 'months' not in existing_columns:
        cursor.execute("ALTER TABLE finance ADD COLUMN months TEXT DEFAULT ''")
        print("✅ months column added to finance table")
    
    if 'category' not in existing_columns:
        cursor.execute("ALTER TABLE finance ADD COLUMN category TEXT DEFAULT 'Fee'")
        print("✅ category column added to finance table")
    
    # ✅ other_expenses টেবিলে category কলাম চেক করুন
    cursor.execute("PRAGMA table_info(other_expenses)")
    expense_columns = [col[1] for col in cursor.fetchall()]
    
    if 'category' not in expense_columns:
        cursor.execute("ALTER TABLE other_expenses ADD COLUMN category TEXT DEFAULT 'General'")
        print("✅ category column added to other_expenses table")
    
    # ✅ expense_categories টেবিল তৈরি করুন (যদি না থাকে)
    cursor.execute("""CREATE TABLE IF NOT EXISTS expense_categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE,
        icon TEXT,
        color TEXT,
        is_active INTEGER DEFAULT 1
    )""")
    
    # ✅ ডিফল্ট ক্যাটাগরি যোগ করুন (যদি খালি থাকে)
    cursor.execute("SELECT COUNT(*) FROM expense_categories")
    if cursor.fetchone()[0] == 0:
        default_categories = [
            ('Salary', '👥', '#10B981'),
            ('Stationary', '📚', '#F59E0B'),
            ('Electricity', '⚡', '#EF4444'),
            ('Rent', '🏢', '#8B5CF6'),
            ('Maintenance', '🔧', '#EC4899'),
            ('Marketing', '📢', '#14B8A6'),
            ('Miscellaneous', '📦', '#6B7280'),
            ('Transport', '🚌', '#F97316'),
            ('Food', '🍲', '#84CC16'),
            ('Fee', '💰', '#3B82F6')
        ]
        for cat in default_categories:
            cursor.execute("INSERT OR IGNORE INTO expense_categories (name, icon, color) VALUES (?, ?, ?)", cat)
    
    # ✅ monthly_salary_summary টেবিল তৈরি করুন
    cursor.execute("""CREATE TABLE IF NOT EXISTS monthly_salary_summary (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        teacher_id TEXT,
        month TEXT,
        year INTEGER,
        total_classes INTEGER DEFAULT 0,
        per_class_rate REAL DEFAULT 0,
        monthly_salary REAL DEFAULT 0,
        total_salary REAL DEFAULT 0,
        paid_amount REAL DEFAULT 0,
        due_amount REAL DEFAULT 0,
        last_updated TEXT,
        FOREIGN KEY (teacher_id) REFERENCES staff(id),
        UNIQUE(teacher_id, month, year)
    )""")
    
    # ✅ staff টেবিলে নতুন কলাম যোগ করুন (যদি না থাকে)
    cursor.execute("PRAGMA table_info(staff)")
    staff_columns = [col[1] for col in cursor.fetchall()]
    
    if 'salary_type' not in staff_columns:
        cursor.execute("ALTER TABLE staff ADD COLUMN salary_type TEXT DEFAULT 'Monthly'")
        print("✅ salary_type column added to staff table")
    
    if 'per_class_rate' not in staff_columns:
        cursor.execute("ALTER TABLE staff ADD COLUMN per_class_rate REAL DEFAULT 0")
        print("✅ per_class_rate column added to staff table")
    
    if 'subject' not in staff_columns:
        cursor.execute("ALTER TABLE staff ADD COLUMN subject TEXT")
        print("✅ subject column added to staff table")
    
    if 'phone' not in staff_columns:
        cursor.execute("ALTER TABLE staff ADD COLUMN phone TEXT")
        print("✅ phone column added to staff table")
    
    if 'due_salary' not in staff_columns:
        cursor.execute("ALTER TABLE staff ADD COLUMN due_salary REAL DEFAULT 0")
        print("✅ due_salary column added to staff table")
    
    # ✅ teacher_attendance টেবিল তৈরি করুন
    cursor.execute("""CREATE TABLE IF NOT EXISTS teacher_attendance (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        teacher_id TEXT,
        date TEXT,
        check_in_time TEXT,
        check_out_time TEXT,
        classes_taken INTEGER DEFAULT 0,
        status TEXT DEFAULT 'Present',
        remarks TEXT,
        FOREIGN KEY (teacher_id) REFERENCES staff(id),
        UNIQUE(teacher_id, date)
    )""")
    
    conn.commit()
    conn.close()
    
    get_reports_dir()  # Reports ফোল্ডার তৈরি
# ডাটাবেজ ইনিশিয়াল করা
init_setup()

class ZayaanifyApp(ctk.CTk):
    def __init__(self):
        # প্রথমে লাইসেন্স চেক করুন
        is_valid, message, license_data = check_license()
        
        if not is_valid and not DEVELOPMENT_MODE:
            self.show_license_error(message)
            sys.exit(1)
        
        super().__init__()
        
        # ওয়াটারমার্ক সেটিংস
        self.watermark_enabled = True
        self.watermark_text = "Zayaanify"
        self.watermark_opacity = 0.3
        
        # লাইসেন্স ডাটা সংরক্ষণ
        self.license_info = license_data
        self.user_role = None
        self.title("Zayaanify ERP - Admission & Management")
        self.geometry("1300x850")
        
        # ক্লাস লেভেলে কালার ভেরিয়েবল ডিফাইন করুন
        self.BG_DARK = "#0D1117"        # মেইন ব্যাকগ্রাউন্ড
        self.CARD_DARK = "#161B22"      # বক্স/কার্ড ব্যাকগ্রাউন্ড
        self.TEXT_PRIMARY = "#E6EDF3"   # অফ-হোয়াইট টেক্সট
        self.TEXT_SECONDARY = "#8B949E" # গ্রে টেক্সট (লেবেল)
        self.ACCENT_BLUE = "#58A6FF"    # নীল অ্যাকসেন্ট
        
        # ১. ডার্ক মোড কালার প্যালেট কনফিগারেশন (উন্নত কন্ট্রাস্টসহ)
        BG_COLOR = ("#F3F4F6", "#0D1117")      # মেইন উইন্ডো ব্যাকগ্রাউন্ড
        SIDEBAR_BG = ("#FFFFFF", "#0D1117")   # সাইডবার ব্যাকগ্রাউন্ড
        TEXT_COLOR = ("#1E40AF", "#58A6FF")    # লোগো কালার
        BTN_TEXT = ("#4B5563", "#E6EDF3")      # মেনু টেক্সট কালার
        HOVER_COLOR = ("#E5E7EB", "#161B22")   # হোভার কালার

        # মেইন উইন্ডো কালার সেট
        self.configure(fg_color=BG_COLOR)

        # ২. ডাটাবেজ কানেকশন এবং টেবিল তৈরি
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            
            # পরীক্ষার তথ্য রাখার টেবিল
            cursor.execute('''CREATE TABLE IF NOT EXISTS exams (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                exam_name TEXT,
                                exam_type TEXT,
                                date TEXT)''')

            # পরীক্ষার নম্বর রাখার টেবিল (total_marks সহ আপডেট করা হয়েছে)
            cursor.execute('''CREATE TABLE IF NOT EXISTS marks (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                student_id TEXT,
                                exam_name TEXT,
                                subject_name TEXT,
                                marks_obtained REAL,
                                total_marks REAL,
                                grade TEXT,
                                gpa REAL)''')
            
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Database Initialization Error: {e}")

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # --- ৩. সাইডবার মেনু (সম্পূর্ণ ডার্ক মোড ফিক্সড) ---
        self.sidebar_frame = ctk.CTkFrame(self, width=260, fg_color=SIDEBAR_BG, corner_radius=0)
        self.sidebar_frame.grid(row=0, column=0, sticky="nsew")
        
        ctk.CTkLabel(self.sidebar_frame, text="Zayaanify", 
                    font=("Inter", 30, "bold"), 
                    text_color=TEXT_COLOR).pack(pady=40)

        # মেনু অপশন
        menu_config = [
            ("Dashboard", self.show_dashboard, "#3B82F6"),       # নীল
            ("Students", self.show_students, "#10B981"),        # সবুজ
            ("Exam Results", self.show_exam_results, "#8B5CF6"),  # বেগুনি
            ("Staff & HR", self.show_staff, "#F59E0B"),         # কমলা
            ("Finance & Ledger", self.show_finance, "#06B6D4"), # সায়ান
            ("Attendance", self.show_attendance, "#EC4899"),    # গোলাপী
            ("Settings", self.show_settings, "#6B7280"),        # ধূসর
            ("Logout", self.show_login, "#EF4444")              # লাল
        ]

        for txt, cmd, color in menu_config:
            btn = ctk.CTkButton(
                self.sidebar_frame, 
                text=txt, 
                command=cmd, 
                corner_radius=10, 
                height=45, 
                fg_color=color,
                text_color="white",
                hover_color=color,
                anchor="w",
                font=("Inter", 14, "bold") 
            )
            btn.pack(padx=20, pady=5, fill="x")

        # ⭐⭐⭐ ৪. মেইন কন্টেইনার (আপডেটেড - গুরুত্বপূর্ণ) ⭐⭐⭐
        self.container = ctk.CTkFrame(self, fg_color="transparent")
        self.container.grid(row=0, column=1, padx=30, pady=25, sticky="nsew")
        
        # এই দুটি লাইন অ্যাড করা হয়েছে - কন্টেইনারকে প্রসারিত হতে দেবে
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)
        
        self.show_login()
        
    def add_total_marks_column(self):  # ✅ ক্লাসের ভিতরে মেথড
        conn = sqlite3.connect(DB_PATH, timeout=5)
        cursor = conn.cursor()
        
        cursor.execute("PRAGMA table_info(marks)")
        columns = [col[1] for col in cursor.fetchall()]
        
        if 'total_marks' not in columns:
            cursor.execute("ALTER TABLE marks ADD COLUMN total_marks REAL")
            print("✅ total_marks column added")
        
        conn.commit()
        conn.close()

    def clear_container(self):
        for widget in self.container.winfo_children(): widget.destroy()

    def show_login(self):
        self.sidebar_frame.grid_forget()
        self.clear_container()
        
        # মূল সাদা বক্স
        box = ctk.CTkFrame(self.container, width=400, height=450, fg_color="#FFFFFF", corner_radius=20, border_width=1, border_color="#E5E7EB")
        box.place(relx=0.5, rely=0.5, anchor="center")
        box.pack_propagate(False)
        
        ctk.CTkLabel(box, text="Zayaanify Login", font=("Inter", 28, "bold"), text_color="#1E40AF").pack(pady=(40, 20))
        
        # ইউজারনেম ফিল্ড
        u = ctk.CTkEntry(box, placeholder_text="Username", width=300, height=45, fg_color="#F3F4F6", text_color="#000000", placeholder_text_color="#6B7280")
        u.pack(pady=10)
        
        # পাসওয়ার্ড ফিল্ড
        p = ctk.CTkEntry(box, placeholder_text="Password", width=300, height=45, show="*", fg_color="#F3F4F6", text_color="#000000", placeholder_text_color="#6B7280")
        p.pack(pady=10)
        
        def login():
            conn = sqlite3.connect(DB_PATH, timeout=5)
            user_data = conn.execute("SELECT role FROM users WHERE username=? AND password=?",
                                    (u.get(), hash_password(p.get()))).fetchone()
            conn.close()
            if user_data:
                self.user_role = user_data[0]
                self.sidebar_frame.grid(row=0, column=0, sticky="nsew")
                self.show_dashboard()
            else:
                messagebox.showerror("Error", "Invalid username or password!")
        
        # ✅ এন্টার বাটন ফাংশনালিটি যোগ করা হলো
        def on_enter(event):
            login()
        
        # ইউজারনেম এবং পাসওয়ার্ড ফিল্ডে এন্টার বাটন বাইন্ড করা
        u.bind('<Return>', on_enter)
        p.bind('<Return>', on_enter)
        
        # লগইন বাটন
        btn = ctk.CTkButton(box, text="Login to System", command=login, width=300, height=50, font=("Inter", 14, "bold"), fg_color="#1E40AF", hover_color="#1E3A8A")
        btn.pack(pady=30)
        
        # ডিফল্ট ফোকাস ইউজারনেম ফিল্ডে দেওয়া
        u.focus()
        
    def show_license_error(self, message):
        """লাইসেন্স এরর দেখান - ফিক্সড ভার্সন"""
        
        # আগের কোনো মেসেজবক্স থাকলে বন্ধ করুন
        try:
            messagebox.showerror
        except:
            pass
        
        error_window = ctk.CTkToplevel()
        error_window.title("License Error")
        error_window.geometry("500x450")  # উইন্ডো বড় করা হয়েছে
        error_window.configure(fg_color="#0D1117")
        
        # উইন্ডোর সাইজ পরিবর্তন করা যাবে না
        error_window.resizable(False, False)
        
        # উইন্ডোকে Always on top করুন
        error_window.attributes('-topmost', True)
        error_window.focus_force()
        error_window.grab_set()  # মোডাল উইন্ডো
        error_window.lift()
        
        # উইন্ডো সেন্টার করুন
        error_window.update_idletasks()
        width = error_window.winfo_width()
        height = error_window.winfo_height()
        x = (error_window.winfo_screenwidth() // 2) - (width // 2)
        y = (error_window.winfo_screenheight() // 2) - (height // 2)
        error_window.geometry(f'{width}x{height}+{x}+{y}')
        
        # X বাটন ক্লোজ করলে exit হবে
        error_window.protocol("WM_DELETE_WINDOW", lambda: self.force_exit())
        
        # মেইন ফ্রেম
        main_frame = ctk.CTkFrame(error_window, fg_color="#161B22", corner_radius=15)
        main_frame.pack(expand=True, fill="both", padx=20, pady=20)
        
        # আইকন
        ctk.CTkLabel(
            main_frame,
            text="🔐",
            font=("Inter", 48)
        ).pack(pady=(30, 10))
        
        # টাইটেল
        ctk.CTkLabel(
            main_frame,
            text="License Required",
            font=("Inter", 24, "bold"),
            text_color="#58A6FF"
        ).pack(pady=10)
        
        # এরর মেসেজ
        ctk.CTkLabel(
            main_frame,
            text=f"❌ {message}",
            font=("Inter", 14),
            text_color="#F59E0B",
            wraplength=400
        ).pack(pady=20)
        
        # হার্ডওয়্যার আইডি ফ্রেম
        hw_frame = ctk.CTkFrame(main_frame, fg_color="#21262D", corner_radius=10)
        hw_frame.pack(pady=10, padx=30, fill="x")
        
        ctk.CTkLabel(
            hw_frame,
            text="Your Hardware ID:",
            font=("Inter", 12),
            text_color="#8B949E"
        ).pack(pady=(10, 5))
        
        hw_id = license_manager.hardware_id
        hw_label = ctk.CTkLabel(
            hw_frame,
            text=hw_id,
            font=("Consolas", 12),
            text_color="#E6EDF3",
            wraplength=350
        )
        hw_label.pack(pady=(0, 10))
        
        def copy_hwid():
            error_window.clipboard_clear()
            error_window.clipboard_append(hw_id)
            # messagebox না দেখিয়ে error_window-এই দেখানো
            copy_label = ctk.CTkLabel(
                hw_frame,
                text="✓ Copied!",
                font=("Inter", 11),
                text_color="#2EA043"
            )
            copy_label.pack(pady=(0, 5))
            error_window.after(2000, copy_label.destroy)  # 2 সেকেন্ড পর মুছে যাবে
        
        ctk.CTkButton(
            hw_frame,
            text="📋 Copy Hardware ID",
            command=copy_hwid,
            width=180,
            height=35,
            fg_color="#238636",
            hover_color="#2EA043"
        ).pack(pady=(0, 15))
        
        # নির্দেশনা
        ctk.CTkLabel(
            main_frame,
            text="Please send this Hardware ID to Zayaanify support\nto get your license file.",
            font=("Inter", 12),
            text_color="#8B949E"
        ).pack(pady=20)
        
        # বাটন ফ্রেম
        button_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        button_frame.pack(pady=10, fill="x")
        
        # Exit বাটন (লাল)
        exit_btn = ctk.CTkButton(
            button_frame,
            text="❌ Exit Application",
            command=self.force_exit,
            width=200,
            height=45,
            fg_color="#EF4444",
            hover_color="#DC2626",
            font=("Inter", 14, "bold")
        )
        exit_btn.pack(pady=10)
        
        # Retry বাটন (ঐচ্ছিক)
        retry_btn = ctk.CTkButton(
            button_frame,
            text="🔄 Retry",
            command=lambda: self.retry_license(error_window),
            width=200,
            height=35,
            fg_color="#3B82F6",
            hover_color="#2563EB",
            font=("Inter", 12)
        )
        retry_btn.pack(pady=5)
        
        # টাস্ক ম্যানেজার ছাড়া বন্ধের নির্দেশনা
        ctk.CTkLabel(
            main_frame,
            text="✓ Press ESC or click Exit to close",
            font=("Inter", 11),
            text_color="#6B7280"
        ).pack(pady=(10, 15))
        
        # কিপ্যাড শর্টকাট
        error_window.bind('<Escape>', lambda e: self.force_exit())
        error_window.bind('<Alt-F4>', lambda e: self.force_exit())
        error_window.bind('<Control-r>', lambda e: self.retry_license(error_window))
        error_window.bind('<Control-R>', lambda e: self.retry_license(error_window))
        
        error_window.wait_window()

    def force_exit(self):
        """জোর করে অ্যাপ্লিকেশন বন্ধ করুন"""
        try:
            self.quit()
            self.destroy()
        except:
            pass
        finally:
            import os
            os._exit(0)

    def retry_license(self, error_window):
        """লাইসেন্স পুনরায় চেক করুন"""
        error_window.destroy()
        
        # লাইসেন্স আবার চেক করুন
        from secure_license import SecureLicenseManager
        license_manager = SecureLicenseManager()
        is_valid, message, _ = license_manager.verify_license()
        
        if is_valid:
            # লাইসেন্স ভ্যালিড হলে অ্যাপ চালিয়ে যান
            self.deiconify()
            self.show_login()
        else:
            # আবার এরর দেখান
            self.show_license_error(message)
        
    def show_staff_payment_history(self, staff_id, staff_name):
        """স্টাফের পেমেন্ট হিস্ট্রি দেখান এবং প্রিন্ট করার অপশন দিন"""
        
        # পপআপ উইন্ডো তৈরি
        history_window = ctk.CTkToplevel(self)
        history_window.title(f"Payment History - {staff_name}")
        history_window.geometry("900x600")
        history_window.configure(fg_color=self.BG_DARK)
        
        # উইন্ডোকে Always on top করুন
        history_window.attributes('-topmost', True)
        history_window.attributes('-topmost', False)  # এরপর সাধারণ মোডে
        
        # মেইন ফ্রেম
        main_frame = ctk.CTkFrame(history_window, fg_color=self.CARD_DARK, corner_radius=15)
        main_frame.pack(expand=True, fill="both", padx=20, pady=20)
        
        # হেডার ফ্রেম
        header_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        header_frame.pack(fill="x", padx=20, pady=(20, 10))
        
        # টাইটেল এবং নাম
        ctk.CTkLabel(
            header_frame,
            text=f"💰 Payment History: {staff_name}",
            font=("Inter", 20, "bold"),
            text_color=self.TEXT_PRIMARY
        ).pack(side="left")
        
        # প্রিন্ট বাটন
        print_btn = ctk.CTkButton(
            header_frame,
            text="🖨️ Print History",
            command=lambda: self.print_staff_payment_history(staff_id, staff_name),
            width=150,
            height=35,
            fg_color="#10B981",
            hover_color="#059669",
            font=("Inter", 13, "bold")
        )
        print_btn.pack(side="right")
        
        # টেবিল ফ্রেম
        table_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        table_frame.pack(expand=True, fill="both", padx=20, pady=10)
        
        # স্ক্রলেবল ফ্রেম
        canvas = tk.Canvas(table_frame, bg=self.CARD_DARK, highlightthickness=0)
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = ctk.CTkFrame(canvas, fg_color="transparent")
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # ডাটাবেজ থেকে পেমেন্ট হিস্ট্রি আনা
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            
            # salary_payments টেবিল থেকে ডাটা আনা
            cursor.execute("""
                SELECT date, month, amount 
                FROM salary_payments 
                WHERE staff_id = ? 
                ORDER BY date DESC
            """, (staff_id,))
            
            payments = cursor.fetchall()
            
            # টোটাল বের করা
            cursor.execute("SELECT SUM(amount) FROM salary_payments WHERE staff_id = ?", (staff_id,))
            total = cursor.fetchone()[0] or 0
            
            conn.close()
            
            if not payments:
                ctk.CTkLabel(
                    scrollable_frame,
                    text="❌ No payment history found for this staff",
                    font=("Inter", 14),
                    text_color=self.TEXT_SECONDARY
                ).pack(pady=50)
            else:
                # হেডার কলাম
                cols_frame = ctk.CTkFrame(scrollable_frame, fg_color="#2D3748", height=40, corner_radius=8)
                cols_frame.pack(fill="x", pady=(0, 10))
                cols_frame.pack_propagate(False)
                
                # কলাম সাজানো
                col1 = ctk.CTkLabel(cols_frame, text="Date", font=("Inter", 13, "bold"), text_color="white", width=200)
                col1.pack(side="left", padx=10)
                
                col2 = ctk.CTkLabel(cols_frame, text="Month", font=("Inter", 13, "bold"), text_color="white", width=250)
                col2.pack(side="left", padx=10)
                
                col3 = ctk.CTkLabel(cols_frame, text="Amount (৳)", font=("Inter", 13, "bold"), text_color="white", width=200)
                col3.pack(side="left", padx=10)
                
                # পেমেন্ট রেকর্ড দেখানো
                for i, (date, month, amount) in enumerate(payments):
                    row_color = "#1E293B" if i % 2 == 0 else "#0F172A"
                    row_frame = ctk.CTkFrame(scrollable_frame, fg_color=row_color, height=35, corner_radius=5)
                    row_frame.pack(fill="x", pady=1)
                    row_frame.pack_propagate(False)
                    
                    ctk.CTkLabel(row_frame, text=date, font=("Inter", 12), text_color=self.TEXT_PRIMARY, width=200).pack(side="left", padx=10)
                    ctk.CTkLabel(row_frame, text=month, font=("Inter", 12), text_color=self.TEXT_PRIMARY, width=250).pack(side="left", padx=10)
                    ctk.CTkLabel(row_frame, text=f"৳ {amount:,.2f}", font=("Inter", 12, "bold"), text_color="#10B981", width=200).pack(side="left", padx=10)
                
                # টোটাল দেখানো
                total_frame = ctk.CTkFrame(scrollable_frame, fg_color="#2D3748", height=50, corner_radius=8)
                total_frame.pack(fill="x", pady=(20, 0))
                total_frame.pack_propagate(False)
                
                ctk.CTkLabel(
                    total_frame,
                    text=f"Total Paid: ৳ {total:,.2f}",
                    font=("Inter", 16, "bold"),
                    text_color="#10B981"
                ).pack(expand=True)
                
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load payment history: {str(e)}")

    def print_staff_payment_history(self, staff_id, staff_name):
        """স্টাফের পেমেন্ট হিস্ট্রি PDF আকারে প্রিন্ট করুন"""
        
        try:
            # ডাটা সংগ্রহ
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            
            # পেমেন্ট হিস্ট্রি চেক করা
            cursor.execute("""
                SELECT COUNT(*) FROM salary_payments WHERE staff_id = ?
            """, (staff_id,))
            
            count = cursor.fetchone()[0]
            
            if count == 0:
                messagebox.showwarning("No Data", "No payment history found to print!")
                conn.close()
                return
            
            cursor.execute("""
                SELECT date, month, amount 
                FROM salary_payments 
                WHERE staff_id = ? 
                ORDER BY date DESC
            """, (staff_id,))
            
            payments = cursor.fetchall()
            
            cursor.execute("SELECT SUM(amount) FROM salary_payments WHERE staff_id = ?", (staff_id,))
            total = cursor.fetchone()[0] or 0
            
            # স্কুল তথ্য
            cursor.execute("SELECT name, address, contact FROM school_info WHERE id=1")
            school = cursor.fetchone()
            school_name = school[0] if school else "Zayaanify Coaching"
            school_address = school[1] if school else "Dhaka, Bangladesh"
            school_contact = school[2] if school else "01XXXXXXXXX"
            
            conn.close()
            
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas
            from reportlab.lib import colors
            from reportlab.platypus import Table, TableStyle
            from reportlab.lib.units import inch
            import datetime
            
            safe_name = staff_name.replace(" ", "_").replace("'", "").replace('"', '')
            filename = os.path.join(get_reports_dir(), f"{safe_name}_Payment_History_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf")
            
            # PDF তৈরি
            c = canvas.Canvas(filename, pagesize=A4)
            width, height = A4
            
            # হেডার
            c.setFont("Helvetica-Bold", 16)
            c.drawString(50, height - 50, school_name)
            
            c.setFont("Helvetica", 10)
            c.drawString(50, height - 70, school_address)
            c.drawString(50, height - 85, f"Contact: {school_contact}")
            
            # রিপোর্ট টাইটেল
            c.setFont("Helvetica-Bold", 14)
            c.drawString(50, height - 120, f"Staff Payment History Report")
            
            c.setFont("Helvetica", 12)
            c.drawString(50, height - 140, f"Staff Name: {staff_name}")
            c.drawString(50, height - 155, f"Staff ID: {staff_id}")
            c.drawString(50, height - 170, f"Report Date: {datetime.datetime.now().strftime('%d-%m-%Y %H:%M')}")
            
            # টেবিল ডেটা তৈরি
            data = [["Date", "Month", "Amount (৳)"]]
            for payment in payments:
                data.append([payment[0], payment[1], f"{payment[2]:,.2f}"])
            
            # টেবিল তৈরি
            table = Table(data, colWidths=[120, 200, 120])
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 12),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('FONTSIZE', (0, 1), (-1, -1), 10),
            ]))
            
            # টেবিলের পজিশন ক্যালকুলেশন
            table_width, table_height = table.wrap(0, 0)
            table_x = (width - table_width) / 2  # সেন্টার করার জন্য
            table_y = height - 250 - table_height
            
            # টেবিল আঁকা
            table.drawOn(c, table_x, table_y)
            
            # টোটাল
            c.setFont("Helvetica-Bold", 12)
            c.drawString(50, table_y - 30, f"Total Paid: ৳ {total:,.2f}")
            
            # ফুটার
            c.setFont("Helvetica", 8)
            c.drawString(50, 50, f"Generated by Zayaanify ERP - {datetime.datetime.now().strftime('%d-%m-%Y %H:%M:%S')}")
            
            # পৃষ্ঠা নম্বর
            c.drawString(width - 100, 50, "Page 1")
            
            # PDF সেভ করা
            c.save()
            
            # সাফল্যের বার্তা
            messagebox.showinfo("Success", f"Payment history PDF saved successfully!\n\nFile: {filename}")
            
            # PDF ওপেন করার অপশন
            if messagebox.askyesno("Open PDF", "Do you want to open the PDF file?"):
                try:
                    if sys.platform == 'win32':
                        os.startfile(filename)
                    elif sys.platform == 'darwin':  # macOS
                        subprocess.run(['open', filename])
                    else:  # linux
                        subprocess.run(['xdg-open', filename])
                except Exception as e:
                    messagebox.showinfo("Info", f"PDF saved at: {os.path.abspath(filename)}")
                
        except Exception as e:
            import traceback
            error_details = traceback.format_exc()
            print(f"PDF Generation Error: {error_details}")  # কনসোলে ডিটেইল্ড এরর দেখাবে
            messagebox.showerror("Error", f"Failed to generate PDF: {str(e)}\n\nCheck console for details.")

    # --- অ্যাডভান্সড ড্যাশবোর্ড উইজেটস (এক্সাম বাটনসহ আপডেট করা হয়েছে) ---
    def show_dashboard(self):
        self.clear_container()
        
        # ডাটাবেজ থেকে তথ্য সংগ্রহ
        conn = sqlite3.connect(DB_PATH, timeout=5)
        cur = conn.cursor()
        
        total_s = cur.execute("SELECT COUNT(*) FROM students").fetchone()[0] or 0
        active_s = cur.execute("SELECT COUNT(*) FROM students WHERE status='Active'").fetchone()[0] or 0
        inactive_s = total_s - active_s
        income = cur.execute("SELECT SUM(amount) FROM finance").fetchone()[0] or 0
        expense = (cur.execute("SELECT SUM(amount) FROM salary_payments").fetchone()[0] or 0) + \
                (cur.execute("SELECT SUM(amount) FROM other_expenses").fetchone()[0] or 0)
        s_info = cur.execute("SELECT name FROM school_info WHERE id=1").fetchone()
        s_name = s_info[0] if s_info else "Zayaanify"
        
        # নোটিফিকেশনের জন্য ডাটা সংগ্রহ
        from datetime import datetime
        
        today = datetime.now().strftime("%m-%d")
        
        # বাকি ফির তালিকা
        due_students = []
        students = cur.execute("SELECT id, name, class FROM students WHERE status='Active'").fetchall()
        for s in students:
            last_payment = cur.execute(
                "SELECT date, amount FROM finance WHERE student_id=? AND type='Fee' ORDER BY date DESC LIMIT 1", 
                (s[0],)
            ).fetchone()
            
            if last_payment:
                payment_date = datetime.strptime(last_payment[0], "%Y-%m-%d")
                days_diff = (datetime.now() - payment_date).days
                if days_diff > 30:
                    due_students.append({
                        'id': s[0],
                        'name': s[1],
                        'class': s[2],
                        'amount': last_payment[1],
                        'days': days_diff
                    })
        
        # আজকের জন্মদিন
        try:
            today_birthdays = cur.execute(
                "SELECT id, name, class FROM students WHERE substr(dob, 6, 5) = ?", 
                (today,)
            ).fetchall()
        except:
            today_birthdays = []
        
        try:
            staff_birthdays = cur.execute(
                "SELECT id, name, role FROM staff WHERE substr(dob, 6, 5) = ?", 
                (today,)
            ).fetchall()
        except:
            staff_birthdays = []
        
        conn.close()
        
        # মেইন কন্টেইনার (স্ক্রল ছাড়া সব কন্টেন্ট ফিট হবে)
        main_container = ctk.CTkFrame(self.container, fg_color="transparent")
        main_container.pack(fill="both", expand=True)
        
        # ========== ১. স্বাগতম ব্যানার ==========
        banner = ctk.CTkFrame(main_container, height=60, fg_color="#1E40AF", corner_radius=12)
        banner.pack(fill="x", pady=(0, 10))
        banner.pack_propagate(False)
        ctk.CTkLabel(banner, text=f"Welcome to {s_name} Admin Panel", 
                    font=("Inter", 18, "bold"), text_color="white").pack(expand=True)
        
        # ========== ২. স্ট্যাটাস কার্ড (৩টি পাশাপাশি) ==========
        card_frame = ctk.CTkFrame(main_container, fg_color="transparent")
        card_frame.pack(fill="x", pady=5)
        
        # Net Balance Card
        card1 = ctk.CTkFrame(card_frame, fg_color=("white", "#161B22"), corner_radius=12, height=90)
        card1.pack(side="left", padx=(0, 10), fill="both", expand=True)
        card1.pack_propagate(False)
        ctk.CTkLabel(card1, text="Net Balance", font=("Inter", 11), text_color=("gray20", "gray70")).pack(pady=(12, 2))
        ctk.CTkLabel(card1, text=f"BDT {income - expense:,.0f}", font=("Inter", 18, "bold"), text_color="#10B981").pack()
        
        # Total Students Card
        card2 = ctk.CTkFrame(card_frame, fg_color=("white", "#161B22"), corner_radius=12, height=90)
        card2.pack(side="left", padx=(0, 10), fill="both", expand=True)
        card2.pack_propagate(False)
        ctk.CTkLabel(card2, text="Total Students", font=("Inter", 11), text_color=("gray20", "gray70")).pack(pady=(12, 2))
        ctk.CTkLabel(card2, text=str(total_s), font=("Inter", 18, "bold"), text_color="#3B82F6").pack()
        
        # Student Status Card
        card3 = ctk.CTkFrame(card_frame, fg_color=("white", "#161B22"), corner_radius=12, height=90)
        card3.pack(side="left", fill="both", expand=True)
        card3.pack_propagate(False)
        ctk.CTkLabel(card3, text="Student Status", font=("Inter", 11), text_color=("gray20", "gray70")).pack(pady=(12, 2))
        
        status_frame = ctk.CTkFrame(card3, fg_color="transparent")
        status_frame.pack()
        
        ctk.CTkLabel(status_frame, text=f"Active: {active_s}", font=("Inter", 11), text_color="#10B981").pack(side="left", padx=2)
        ctk.CTkLabel(status_frame, text="|", font=("Inter", 11), text_color=("gray40", "gray60")).pack(side="left", padx=2)
        ctk.CTkLabel(status_frame, text=f"Inactive: {inactive_s}", font=("Inter", 11), text_color="#EF4444").pack(side="left", padx=2)
        
        # ========== ৩. টুডে'স ওভারভিউ ==========
        self.create_today_overview(main_container)
        
        # ========== ৪. কুইক অ্যাকশন বাটন ==========
        quick_frame = ctk.CTkFrame(main_container, fg_color="transparent")
        quick_frame.pack(fill="x", pady=8)
        
        ctk.CTkLabel(
            quick_frame, 
            text="⚡ Quick Actions", 
            font=("Inter", 15, "bold"),
            text_color=("gray20", "gray70")
        ).pack(anchor="w", pady=(0, 5))
        
        actions_frame = ctk.CTkFrame(quick_frame, fg_color=("white", "#161B22"), corner_radius=12)
        actions_frame.pack(fill="x")
        
        # বাটন কনফিগারেশন
        button_configs = [
            ("📝 Admission", self.add_student_popup, "#3B82F6"),
            ("📊 Attendance", self.show_attendance, "#8B5CF6"),
            ("💰 Collect Fee", self.add_finance_popup, "#10B981"),
            ("👥 Staff Payroll", self.add_salary_popup, "#F59E0B"),
            ("💾 Backup Data", self.backup_database, "#6B7280")
        ]
        
        # প্রথম সারি - ৩টি বাটন
        row1 = ctk.CTkFrame(actions_frame, fg_color="transparent")
        row1.pack(fill="x", padx=8, pady=(8, 3))
        
        for i in range(3):
            text, cmd, color = button_configs[i]
            btn = ctk.CTkButton(
                row1, 
                text=text, 
                command=cmd, 
                fg_color=color, 
                hover_color=color, 
                height=32, 
                corner_radius=6,
                font=("Inter", 11, "bold")
            )
            btn.pack(side="left", padx=2, expand=True, fill="x")
        
        # দ্বিতীয় সারি - ২টি বাটন
        row2 = ctk.CTkFrame(actions_frame, fg_color="transparent")
        row2.pack(fill="x", padx=8, pady=(3, 8))
        
        for i in range(3, 5):
            text, cmd, color = button_configs[i]
            btn = ctk.CTkButton(
                row2, 
                text=text, 
                command=cmd, 
                fg_color=color, 
                hover_color=color, 
                height=32, 
                corner_radius=6,
                font=("Inter", 11, "bold")
            )
            btn.pack(side="left", padx=2, expand=True, fill="x")
        
        # ========== ৫. নোটিফিকেশন সেকশন ==========
        notification_frame = ctk.CTkFrame(main_container, fg_color="transparent")
        notification_frame.pack(fill="both", expand=True, pady=8)
        
        ctk.CTkLabel(
            notification_frame, 
            text="🔔 Notifications & Alerts", 
            font=("Inter", 15, "bold"),
            text_color=("gray20", "gray70")
        ).pack(anchor="w", pady=(0, 5))
        
        notif_card = ctk.CTkFrame(notification_frame, fg_color=("white", "#161B22"), corner_radius=12)
        notif_card.pack(fill="both", expand=True)
        
        # বাকি ফি সেকশন
        if due_students:
            due_header = ctk.CTkFrame(notif_card, fg_color="transparent")
            due_header.pack(fill="x", padx=12, pady=(8, 3))
            
            ctk.CTkLabel(
                due_header, 
                text=f"⚠️ Pending Dues ({len(due_students)})",
                font=("Inter", 12, "bold"),
                text_color="#F59E0B"
            ).pack(side="left")
            
            ctk.CTkButton(
                due_header,
                text="View",
                command=lambda: self.show_finance(),
                width=50,
                height=22,
                fg_color="transparent",
                border_width=1,
                border_color="#F59E0B",
                text_color="#F59E0B",
                hover_color="#F59E0B20",
                font=("Inter", 9)
            ).pack(side="right")
            
            for student in due_students[:3]:
                due_item = ctk.CTkFrame(notif_card, fg_color="transparent")
                due_item.pack(fill="x", padx=15, pady=1)
                
                text_color = "#EF4444" if student['days'] > 60 else "#F59E0B"
                
                lbl = ctk.CTkLabel(
                    due_item, 
                    text=f"• {student['name']} - Class {student['class']} (BDT {student['amount']})",
                    font=("Inter", 10),
                    text_color=text_color,
                    anchor="w"
                )
                lbl.pack(side="left", fill="x", expand=True)
                lbl.bind("<Button-1>", lambda e, sid=student['id']: self.show_student_details(sid))
        else:
            ctk.CTkLabel(
                notif_card, 
                text="✅ No pending dues",
                font=("Inter", 11), 
                text_color="#10B981"
            ).pack(anchor="w", padx=12, pady=(8, 3))
        
        # আলাদা লাইন
        ctk.CTkFrame(notif_card, height=1, fg_color=("gray70", "gray30")).pack(fill="x", padx=12, pady=5)
        
        # জন্মদিন সেকশন
        if today_birthdays or staff_birthdays:
            bday_items = 0
            
            if today_birthdays:
                for student in today_birthdays:
                    bday_item = ctk.CTkFrame(notif_card, fg_color="transparent")
                    bday_item.pack(fill="x", padx=15, pady=1)
                    
                    lbl = ctk.CTkLabel(
                        bday_item, 
                        text=f"🎂 {student[1]} - Class {student[2]}", 
                        font=("Inter", 10),
                        text_color="#EC4899",
                        anchor="w"
                    )
                    lbl.pack(side="left", fill="x", expand=True)
                    lbl.bind("<Button-1>", lambda e, sid=student[0]: self.show_student_details(sid))
                    bday_items += 1
            
            if staff_birthdays:
                for staff in staff_birthdays:
                    bday_item = ctk.CTkFrame(notif_card, fg_color="transparent")
                    bday_item.pack(fill="x", padx=15, pady=1)
                    
                    lbl = ctk.CTkLabel(
                        bday_item, 
                        text=f"🎂 {staff[1]} - {staff[2]}", 
                        font=("Inter", 10),
                        text_color="#8B5CF6",
                        anchor="w"
                    )
                    lbl.pack(side="left", fill="x", expand=True)
                    lbl.bind("<Button-1>", lambda e, sid=staff[0]: self.show_staff_details(sid))
                    bday_items += 1
            
            if bday_items == 0:
                ctk.CTkLabel(
                    notif_card, 
                    text="🎉 No birthdays today", 
                    font=("Inter", 11), 
                    text_color=("gray50", "gray40")
                ).pack(anchor="w", padx=12, pady=(3, 8))
        else:
            ctk.CTkLabel(
                notif_card, 
                text="🎉 No birthdays today", 
                font=("Inter", 11), 
                text_color=("gray50", "gray40")
            ).pack(anchor="w", padx=12, pady=(3, 8))
    
    def create_today_overview(self, parent):
        """আজকের ফি কালেকশন ও অ্যাটেন্ডেন্স দেখানোর ফাংশন (আপনার বিদ্যমান লজিক)"""
        
        # ডাটাবেজ থেকে আজকের তথ্য আনা
        conn = sqlite3.connect(DB_PATH, timeout=5)
        cur = conn.cursor()
        
        today = date.today().strftime("%Y-%m-%d")
        
        today_fee = cur.execute("SELECT COALESCE(SUM(amount), 0) FROM finance WHERE date=?", (today,)).fetchone()[0] or 0
        total_attendance = cur.execute("SELECT COUNT(*) FROM attendance WHERE date=?", (today,)).fetchone()[0] or 0
        total_students = cur.execute("SELECT COUNT(*) FROM students WHERE status='Active'").fetchone()[0] or 1
        attendance_percent = (total_attendance / total_students) * 100
        today_expense = cur.execute("SELECT COALESCE(SUM(amount), 0) FROM other_expenses WHERE date=?", (today,)).fetchone()[0] or 0
        
        conn.close()
        
        # টুডে'স ওভারভিউ ফ্রেম (UI আপডেট)
        is_dark = ctk.get_appearance_mode() == "Dark"
        CARD_BG = "#FFFFFF" if not is_dark else "#1E1E1E"
        TEXT_PRIMARY = "#2E384D" if not is_dark else "#FFFFFF"
        TEXT_SECONDARY = "#8A94A6" if not is_dark else "#9AA0B0"
        BORDER_COLOR = "#E5E7EB"
        
        today_frame = ctk.CTkFrame(parent, fg_color=CARD_BG, corner_radius=12)
        today_frame.pack(fill="x", padx=25, pady=(15, 10))
        
        # হেডার
        header_frame = ctk.CTkFrame(today_frame, fg_color="transparent")
        header_frame.pack(fill="x", padx=20, pady=(15, 10))
        
        ctk.CTkLabel(
            header_frame, 
            text="📅 Today's Overview", 
            font=("Inter", 16, "bold"), 
            text_color=TEXT_PRIMARY
        ).pack(side="left")
        
        from datetime import datetime
        today_date = datetime.now().strftime("%d %B, %Y")
        ctk.CTkLabel(
            header_frame,
            text=today_date,
            font=("Inter", 12),
            text_color=TEXT_SECONDARY
        ).pack(side="right")
        
        # ৩টি কলাম (আপনার বিদ্যমান ডাটা)
        data_frame = ctk.CTkFrame(today_frame, fg_color="transparent")
        data_frame.pack(fill="x", padx=20, pady=(0, 20))
        
        # কলাম ১: ফি কালেকশন
        fee_col = ctk.CTkFrame(data_frame, fg_color="transparent")
        fee_col.pack(side="left", fill="both", expand=True, padx=(0, 10))
        
        fee_header = ctk.CTkFrame(fee_col, fg_color="#2DC36B", corner_radius=8, height=30)
        fee_header.pack(fill="x")
        fee_header.pack_propagate(False)
        ctk.CTkLabel(fee_header, text="💰 Fee Collection", font=("Inter", 12, "bold"), text_color="white").pack(expand=True)
        
        ctk.CTkLabel(
            fee_col, 
            text=f"BDT {today_fee:,.0f}", 
            font=("Inter", 24, "bold"), 
            text_color="#2DC36B"
        ).pack(pady=(10, 5))
        
        # কলাম ২: অ্যাটেন্ডেন্স
        attn_col = ctk.CTkFrame(data_frame, fg_color="transparent")
        attn_col.pack(side="left", fill="both", expand=True, padx=5)
        
        attn_header = ctk.CTkFrame(attn_col, fg_color="#3B5C9C", corner_radius=8, height=30)
        attn_header.pack(fill="x")
        attn_header.pack_propagate(False)
        ctk.CTkLabel(attn_header, text="📝 Attendance", font=("Inter", 12, "bold"), text_color="white").pack(expand=True)
        
        ctk.CTkLabel(
            attn_col, 
            text=f"{attendance_percent:.1f}%", 
            font=("Inter", 24, "bold"), 
            text_color="#3B5C9C"
        ).pack(pady=(10, 0))
        
        ctk.CTkLabel(
            attn_col,
            text=f"({total_attendance}/{total_students} students)",
            font=("Inter", 11),
            text_color=TEXT_SECONDARY
        ).pack()
        
        # কলাম ৩: আজকের খরচ
        exp_col = ctk.CTkFrame(data_frame, fg_color="transparent")
        exp_col.pack(side="left", fill="both", expand=True, padx=(10, 0))
        
        exp_header = ctk.CTkFrame(exp_col, fg_color="#FF5B5B", corner_radius=8, height=30)
        exp_header.pack(fill="x")
        exp_header.pack_propagate(False)
        ctk.CTkLabel(exp_header, text="💸 Today's Expense", font=("Inter", 12, "bold"), text_color="white").pack(expand=True)
        
        ctk.CTkLabel(
            exp_col, 
            text=f"BDT {today_expense:,.0f}", 
            font=("Inter", 24, "bold"), 
            text_color="#FF5B5B"
        ).pack(pady=(10, 5))
        
        return today_frame
    
    def create_notification_section(self, parent, due_students, today_birthdays, staff_birthdays):
        """নোটিফিকেশন সেকশন (আপনার বিদ্যমান লজিক)"""
        
        is_dark = ctk.get_appearance_mode() == "Dark"
        CARD_BG = "#FFFFFF" if not is_dark else "#1E1E1E"
        TEXT_PRIMARY = "#2E384D" if not is_dark else "#FFFFFF"
        TEXT_SECONDARY = "#8A94A6" if not is_dark else "#9AA0B0"
        BORDER_COLOR = "#E5E7EB"
        
        notification_frame = ctk.CTkFrame(parent, fg_color="transparent")
        notification_frame.pack(fill="x", padx=25, pady=(0, 15))
        
        ctk.CTkLabel(
            notification_frame, 
            text="🔔 Notifications & Alerts", 
            font=("Inter", 16, "bold"),
            text_color=TEXT_PRIMARY
        ).pack(anchor="w", pady=(0, 10))
        
        notif_card = ctk.CTkFrame(notification_frame, fg_color=CARD_BG, corner_radius=12)
        notif_card.pack(fill="x")
        
        # বাকি ফি সেকশন
        if due_students:
            due_header = ctk.CTkFrame(notif_card, fg_color="transparent")
            due_header.pack(fill="x", padx=20, pady=(15, 5))
            
            ctk.CTkLabel(
                due_header, 
                text=f"⚠️ Pending Dues ({len(due_students)})",
                font=("Inter", 14, "bold"),
                text_color="#FF8A4C"
            ).pack(side="left")
            
            ctk.CTkButton(
                due_header,
                text="View",
                command=lambda: self.show_finance(),
                width=60,
                height=25,
                fg_color="transparent",
                border_width=1,
                border_color="#FF8A4C",
                text_color="#FF8A4C",
                hover_color="#FF8A4C20",
                font=("Inter", 10)
            ).pack(side="right")
            
            for student in due_students[:3]:
                due_item = ctk.CTkFrame(notif_card, fg_color="transparent")
                due_item.pack(fill="x", padx=25, pady=2)
                
                text_color = "#FF5B5B" if student['days'] > 60 else "#FF8A4C"
                
                lbl = ctk.CTkLabel(
                    due_item, 
                    text=f"• {student['name']} - Class {student['class']} (BDT {student['amount']})",
                    font=("Inter", 12),
                    text_color=text_color,
                    anchor="w"
                )
                lbl.pack(side="left", fill="x", expand=True)
                lbl.bind("<Button-1>", lambda e, sid=student['id']: self.show_student_details(sid))
        else:
            ctk.CTkLabel(
                notif_card, 
                text="✅ No pending dues",
                font=("Inter", 12),
                text_color="#2DC36B"
            ).pack(anchor="w", padx=20, pady=(15, 5))
        
        # আলাদা লাইন
        ctk.CTkFrame(notif_card, height=1, fg_color=BORDER_COLOR if not is_dark else "#2D2D2D").pack(fill="x", padx=20, pady=10)
        
        # জন্মদিন সেকশন
        if today_birthdays or staff_birthdays:
            bday_items = 0
            
            if today_birthdays:
                for student in today_birthdays:
                    bday_item = ctk.CTkFrame(notif_card, fg_color="transparent")
                    bday_item.pack(fill="x", padx=25, pady=2)
                    
                    lbl = ctk.CTkLabel(
                        bday_item, 
                        text=f"🎂 {student[1]} - Class {student[2]}",
                        font=("Inter", 12),
                        text_color="#EC4899",
                        anchor="w"
                    )
                    lbl.pack(side="left", fill="x", expand=True)
                    lbl.bind("<Button-1>", lambda e, sid=student[0]: self.show_student_details(sid))
                    bday_items += 1
            
            if staff_birthdays:
                for staff in staff_birthdays:
                    bday_item = ctk.CTkFrame(notif_card, fg_color="transparent")
                    bday_item.pack(fill="x", padx=25, pady=2)
                    
                    lbl = ctk.CTkLabel(
                        bday_item, 
                        text=f"🎂 {staff[1]} - {staff[2]}",
                        font=("Inter", 12),
                        text_color="#8B5CF6",
                        anchor="w"
                    )
                    lbl.pack(side="left", fill="x", expand=True)
                    lbl.bind("<Button-1>", lambda e, sid=staff[0]: self.show_staff_details(sid))
                    bday_items += 1
            
            if bday_items == 0:
                ctk.CTkLabel(
                    notif_card, 
                    text="🎉 No birthdays today",
                    font=("Inter", 12),
                    text_color=TEXT_SECONDARY
                ).pack(anchor="w", padx=20, pady=(5, 15))
        else:
            ctk.CTkLabel(
                notif_card, 
                text="🎉 No birthdays today",
                font=("Inter", 12),
                text_color=TEXT_SECONDARY
            ).pack(anchor="w", padx=20, pady=(5, 15))
    
    def update_dashboard_charts_in_frame(self, parent_frame):
        """আপনার বিদ্যমান চার্ট ফাংশনের মডিফাইড ভার্সন - নির্দিষ্ট ফ্রেমে দেখানোর জন্য"""
        
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        
        # বর্তমানে সফটওয়্যার কোন মোডে আছে তা চেক করা
        current_mode = ctk.get_appearance_mode()
        
        # মোড অনুযায়ী প্রিমিয়াম কালার প্যালেট
        if current_mode == "Dark":
            bg_color = "#0D1117"
            text_color = "#E6EDF3"
            grid_color = "#30363D"
            bar_color = "#58A6FF"
        else:
            bg_color = "#FFFFFF"
            text_color = "#1C1E21"
            grid_color = "#E5E7EB"
            bar_color = "#1E40AF"
        
        # ডাটাবেজ থেকে তথ্য আনা (আপনার বিদ্যমান লজিক)
        conn = sqlite3.connect(DB_PATH, timeout=5)
        cur = conn.cursor()
        
        # বিভিন্ন ক্লাসের স্টুডেন্ট সংখ্যা (আপনার ডাটাবেজ স্ট্রাকচার অনুযায়ী)
        classes = ['Class 6', 'Class 7', 'Class 8', 'Class 9', 'Class 10']
        values = []
        
        for cls in classes:
            count = cur.execute("SELECT COUNT(*) FROM students WHERE class=?", (cls,)).fetchone()[0] or 0
            values.append(count)
        
        conn.close()
        
        # যদি কোনো ডাটা না থাকে, তাহলে ডামি ডাটা দেখান
        if sum(values) == 0:
            values = [45, 70, 55, 90, 65]
        
        # গ্রাফ তৈরি
        fig, ax = plt.subplots(figsize=(6, 3.5), facecolor=bg_color, dpi=100)
        ax.set_facecolor(bg_color)
        
        # বার চার্ট অঙ্কন
        bars = ax.bar(classes, values, color=bar_color, edgecolor=bg_color, linewidth=1, width=0.6)
        
        # গ্রাফের সৌন্দর্য বর্ধন
        ax.set_title("Student Enrollment Overview", color=text_color, fontsize=12, fontweight='bold', pad=15)
        
        # অক্ষের লেখা এবং কালার সেট
        ax.tick_params(axis='x', colors=text_color, labelsize=9)
        ax.tick_params(axis='y', colors=text_color, labelsize=9)
        
        # গ্রিড লাইন
        ax.yaxis.grid(True, linestyle='--', alpha=0.2, color=text_color)
        ax.set_axisbelow(True)
        
        # বর্ডার নিয়ন্ত্রণ
        for spine in ax.spines.values():
            spine.set_edgecolor(grid_color)
            spine.set_linewidth(1)
        
        # বারগুলোর ওপরে ভ্যালু দেখানো
        for bar in bars:
            height = bar.get_height()
            if height > 0:
                ax.text(bar.get_x() + bar.get_width()/2., height + 1,
                        f'{int(height)}', ha='center', va='bottom', color=text_color, fontsize=9)
        
        fig.tight_layout()
        
        # চার্টটি প্রদর্শন
        canvas = FigureCanvasTkAgg(fig, master=parent_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(pady=10, padx=10, fill="both", expand=True)
    
    def update_dashboard_charts(self):
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

        # ১. পুরনো গ্রাফ ক্লিয়ার করা (যাতে একটার নিচে আরেকটা জমা না হয়)
        for widget in self.container.winfo_children():
            widget.destroy()

        # বর্তমানে সফটওয়্যার কোন মোডে আছে তা চেক করা
        current_mode = ctk.get_appearance_mode()
        
        # ২. মোড অনুযায়ী প্রিমিয়াম কালার প্যালেট
        if current_mode == "Dark":
            bg_color = "#0D1117"        # ডিপ নেভি ব্ল্যাক
            text_color = "#E6EDF3"      # অফ-হোয়াইট টেক্সট
            grid_color = "#30363D"      # বর্ডার কালার
            bar_color = "#58A6FF"       # উজ্জ্বল নীল বার
        else:
            bg_color = "#FFFFFF"
            text_color = "#1C1E21"
            grid_color = "#E5E7EB"
            bar_color = "#1E40AF"       # গাঢ় নীল বার

        # ৩. গ্রাফ তৈরি (dpi বাড়িয়ে কোয়ালিটি উন্নত করা হয়েছে)
        fig, ax = plt.subplots(figsize=(7, 4), facecolor=bg_color, dpi=100)
        ax.set_facecolor(bg_color)

        # ডাটাবেজ থেকে তথ্য আনার জন্য জায়গা (আপাতত ডামি ডাটা)
        categories = ['Class A', 'Class B', 'Class C', 'Class D']
        values = [45, 70, 55, 90]

        # বার চার্ট অঙ্কন
        bars = ax.bar(categories, values, color=bar_color, edgecolor=bg_color, linewidth=1, width=0.6)

        # ৪. গ্রাফের সৌন্দর্য বর্ধন (Styling)
        ax.set_title("Student Enrollment Overview", color=text_color, fontsize=14, fontweight='bold', pad=20)
        
        # অক্ষের (Axis) লেখা এবং কালার সেট
        ax.tick_params(axis='x', colors=text_color, labelsize=10)
        ax.tick_params(axis='y', colors=text_color, labelsize=10)
        
        # গ্রিড লাইন (শুধু Y অক্ষে হালকা করে দেখানো)
        ax.yaxis.grid(True, linestyle='--', alpha=0.2, color=text_color)
        ax.set_axisbelow(True) # গ্রিডকে বারের নিচে রাখা

        # চারদিকের বর্ডার (Spines) নিয়ন্ত্রণ
        for spine in ax.spines.values():
            spine.set_edgecolor(grid_color)
            spine.set_linewidth(1)

        # ৫. বারগুলোর ওপরে ভ্যালু দেখানো (Data Labels)
        for bar in bars:
            height = bar.get_height()
            ax.text(bar.get_x() + bar.get_width()/2., height + 1,
                    f'{int(height)}', ha='center', va='bottom', color=text_color, fontsize=10)

        # টাইট লেআউট (যাতে চারপাশ কেটে না যায়)
        fig.tight_layout()

        # ৬. চার্টটি কন্টেইনারে প্রদর্শন
        canvas = FigureCanvasTkAgg(fig, master=self.container) 
        canvas.draw()
        canvas.get_tk_widget().pack(pady=10, padx=10, fill="both", expand=True)
            
    def add_salary_popup(self):
        """স্টাফ স্যালারি পেমেন্ট যোগ করার পপআপ"""
        
        # অপারেটর চেক (আপনার backup_database এর মত)
        if hasattr(self, 'user_role') and self.user_role == "Operator":
            messagebox.showwarning("Access Denied", "❌ Only admins can process salary payments!")
            return
        
        # পপআপ উইন্ডো তৈরি
        popup = ctk.CTkToplevel(self)
        popup.title("Staff Salary Payment")
        popup.geometry("450x500")
        popup.attributes("-topmost", True)
        
        # মেইন ফ্রেম
        main_frame = ctk.CTkFrame(popup, fg_color=("white", "#161B22"), corner_radius=15)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # টাইটেল
        ctk.CTkLabel(
            main_frame,
            text="💰 Staff Salary Payment",
            font=("Inter", 20, "bold"),
            text_color=("gray20", "gray70")
        ).pack(pady=(20, 15))
        
        # স্টাফ আইডি
        ctk.CTkLabel(main_frame, text="Staff ID:", font=("Inter", 12), 
                    text_color=("gray20", "gray70")).pack(anchor="w", padx=30)
        staff_id_entry = ctk.CTkEntry(main_frame, placeholder_text="Enter Staff ID", 
                                    width=350, height=38)
        staff_id_entry.pack(pady=(5, 15))
        
        # স্টাফ নাম (ঐচ্ছিক - অটো ফিলের জন্য)
        ctk.CTkLabel(main_frame, text="Staff Name (Optional):", font=("Inter", 12),
                    text_color=("gray20", "gray70")).pack(anchor="w", padx=30)
        staff_name_entry = ctk.CTkEntry(main_frame, placeholder_text="Enter Staff Name",
                                        width=350, height=38)
        staff_name_entry.pack(pady=(5, 15))
        
        # মাস নির্বাচন
        ctk.CTkLabel(main_frame, text="Select Month:", font=("Inter", 12),
                    text_color=("gray20", "gray70")).pack(anchor="w", padx=30)
        
        months = ["January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December"]
        
        current_month = months[date.today().month - 1]
        month_combo = ctk.CTkComboBox(main_frame, values=months, width=350, height=38,
                                    fg_color=("white", "#0D1117"),
                                    button_color="#3B82F6")
        month_combo.pack(pady=(5, 15))
        month_combo.set(current_month)
        
        # স্যালারি পরিমাণ
        ctk.CTkLabel(main_frame, text="Amount (৳):", font=("Inter", 12),
                    text_color=("gray20", "gray70")).pack(anchor="w", padx=30)
        amount_entry = ctk.CTkEntry(main_frame, placeholder_text="Enter Salary Amount",
                                    width=350, height=38)
        amount_entry.pack(pady=(5, 15))
        
        def save_salary():
            """স্যালারি সেভ করার ফাংশন"""
            staff_id = staff_id_entry.get().strip()
            staff_name = staff_name_entry.get().strip()
            month = month_combo.get()
            amount = amount_entry.get().strip()
            
            # ভ্যালিডেশন
            if not staff_id:
                messagebox.showwarning("Warning", "❌ Please enter Staff ID!")
                return
            
            if not amount:
                messagebox.showwarning("Warning", "❌ Please enter amount!")
                return
            
            try:
                amount_float = float(amount)
                if amount_float <= 0:
                    messagebox.showwarning("Warning", "❌ Amount must be greater than zero!")
                    return
            except ValueError:
                messagebox.showwarning("Warning", "❌ Please enter a valid amount!")
                return
            
            # ডাটাবেজে সেভ
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                
                # যদি স্টাফ আইডি না থাকে, তাহলে নতুন স্টাফ এন্ট্রি তৈরি (যদি নাম দেওয়া থাকে)
                if staff_name:
                    # চেক করে দেখা স্টাফ আইডি আছে কিনা
                    existing = conn.execute("SELECT id FROM staff WHERE id=?", (staff_id,)).fetchone()
                    if not existing:
                        # নতুন স্টাফ যোগ
                        conn.execute("INSERT INTO staff (id, name, role, salary) VALUES (?, ?, ?, ?)",
                                (staff_id, staff_name, "Staff", 0))
                
                # স্যালারি পেমেন্ট সেভ
                today_date = date.today().strftime("%Y-%m-%d")
                conn.execute("INSERT INTO salary_payments (staff_id, amount, month, date) VALUES (?, ?, ?, ?)",
                        (staff_id, amount_float, month, today_date))
                
                conn.commit()
                conn.close()
                
                messagebox.showinfo("Success", f"✅ Salary payment recorded successfully!\nStaff ID: {staff_id}\nAmount: ৳ {amount_float:,.2f}\nMonth: {month}")
                popup.destroy()
                
                # ফিন্যান্স ট্যাব রিফ্রেশ (যদি খোলা থাকে)
                if hasattr(self, 'refresh_finance_table'):
                    self.refresh_finance_table()
                    
            except Exception as e:
                messagebox.showerror("Error", f"❌ Failed to save salary: {str(e)}")
        
        # সেভ বাটন
        ctk.CTkButton(
            main_frame,
            text="Process Payment",
            command=save_salary,
            fg_color="#10B981",
            hover_color="#059669",
            height=45,
            font=("Inter", 14, "bold"),
            corner_radius=8
        ).pack(pady=(20, 10))
        
        # ক্যানসেল বাটন
        ctk.CTkButton(
            main_frame,
            text="Cancel",
            command=popup.destroy,
            fg_color="transparent",
            text_color=("gray40", "gray60"),
            hover_color=("#E5E7EB", "#2D2D2D"),
            height=35,
            font=("Inter", 12)
        ).pack(pady=(0, 15))
        
        popup.grab_set()
            
    def show_exam_tab(self):
        self.clear_container()
        
        # শিরোনাম অংশ
        header = ctk.CTkFrame(self.container, fg_color="transparent")
        header.pack(fill="x", pady=(0, 20))
        
        ctk.CTkLabel(header, text="Exam Management & Records", font=("Inter", 24, "bold"), text_color="#1E40AF").pack(side="left")
        
        # নতুন নম্বর যোগ করার বাটন
        ctk.CTkButton(header, text="+ Add New Marks", command=self.add_marks_popup, 
                       fg_color="#10B981", height=40).pack(side="right")

        # রেজাল্ট দেখার টেবিল
        table_frame = ctk.CTkFrame(self.container, fg_color="#FFFFFF", corner_radius=15)
        table_frame.pack(fill="both", expand=True)

        from tkinter import ttk
        columns = ("Student ID", "Subject", "Marks", "Grade", "GPA")
        
        # টেবিল স্টাইল
        style = ttk.Style()
        style.configure("Custom.Treeview", rowheight=30, font=("Inter", 11))
        
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", style="Custom.Treeview")
        
        for col in columns:
            tree.heading(col, text=col)
            tree.column(col, width=150, anchor="center")
        
        # ডাটাবেজ থেকে রেজাল্ট নিয়ে আসা
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            results = conn.execute("SELECT student_id, subject_name, marks_obtained, grade, gpa FROM marks").fetchall()
            conn.close()
            for row in results:
                tree.insert("", "end", values=row)
        except Exception as e:
            print(f"Database Error: {e}")

        tree.pack(fill="both", expand=True, padx=10, pady=10)


    def show_student_details(self, student_id):
        """ড্যাশবোর্ড থেকে স্টুডেন্টের বিস্তারিত দেখানো"""
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            student = conn.execute(
                "SELECT id, name, class, status, father, mother, phone, address, join_date FROM students WHERE id=?",
                (student_id,)
            ).fetchone()
            conn.close()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load student details: {e}")
            return

        if not student:
            messagebox.showwarning("Not Found", f"Student ID '{student_id}' not found!")
            return

        win = ctk.CTkToplevel(self)
        win.title(f"Student Details - {student[1]}")
        win.geometry("500x400")
        win.configure(fg_color=self.BG_DARK)
        win.attributes('-topmost', True)
        win.after(200, lambda: win.attributes('-topmost', False))

        frame = ctk.CTkFrame(win, fg_color=self.CARD_DARK, corner_radius=15)
        frame.pack(expand=True, fill="both", padx=20, pady=20)

        ctk.CTkLabel(frame, text=f"👤 {student[1]}", font=("Inter", 20, "bold"),
                     text_color=self.TEXT_PRIMARY).pack(pady=(20, 10))

        labels = [
            ("ID", student[0]), ("Class", student[2]), ("Status", student[3]),
            ("Father", student[4]), ("Mother", student[5]), ("Phone", student[6]),
            ("Address", student[7]), ("Join Date", student[8])
        ]
        for key, val in labels:
            row = ctk.CTkFrame(frame, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=2)
            ctk.CTkLabel(row, text=f"{key}:", font=("Inter", 12), text_color=self.TEXT_SECONDARY,
                         width=90, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=str(val) if val else "-", font=("Inter", 12),
                         text_color=self.TEXT_PRIMARY, anchor="w").pack(side="left")

        ctk.CTkButton(frame, text="Close", command=win.destroy,
                      fg_color="#EF4444", hover_color="#DC2626",
                      width=120, height=35).pack(pady=20)

    def show_staff_details(self, staff_id):
        """ড্যাশবোর্ড থেকে স্টাফের বিস্তারিত দেখানো"""
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            staff = conn.execute(
                "SELECT id, name, role, salary, salary_type, subject, phone FROM staff WHERE id=?",
                (staff_id,)
            ).fetchone()
            conn.close()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load staff details: {e}")
            return

        if not staff:
            messagebox.showwarning("Not Found", f"Staff ID '{staff_id}' not found!")
            return

        win = ctk.CTkToplevel(self)
        win.title(f"Staff Details - {staff[1]}")
        win.geometry("500x380")
        win.configure(fg_color=self.BG_DARK)
        win.attributes('-topmost', True)
        win.after(200, lambda: win.attributes('-topmost', False))

        frame = ctk.CTkFrame(win, fg_color=self.CARD_DARK, corner_radius=15)
        frame.pack(expand=True, fill="both", padx=20, pady=20)

        ctk.CTkLabel(frame, text=f"👨‍🏫 {staff[1]}", font=("Inter", 20, "bold"),
                     text_color=self.TEXT_PRIMARY).pack(pady=(20, 10))

        labels = [
            ("ID", staff[0]), ("Role", staff[2]), ("Salary (৳)", staff[3]),
            ("Salary Type", staff[4]), ("Subject", staff[5]), ("Phone", staff[6])
        ]
        for key, val in labels:
            row = ctk.CTkFrame(frame, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=2)
            ctk.CTkLabel(row, text=f"{key}:", font=("Inter", 12), text_color=self.TEXT_SECONDARY,
                         width=100, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=str(val) if val else "-", font=("Inter", 12),
                         text_color=self.TEXT_PRIMARY, anchor="w").pack(side="left")

        ctk.CTkButton(frame, text="Close", command=win.destroy,
                      fg_color="#EF4444", hover_color="#DC2626",
                      width=120, height=35).pack(pady=20)

    # --- স্টুডেন্ট মডিউল (ফিক্সড) ---
    def show_students(self):
        self.clear_container()
        
        # মেইন কন্টেইনার - ট্রান্সপারেন্ট
        main_frame = ctk.CTkFrame(self.container, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # নির্বাচিত স্টুডেন্ট আইডি রাখার জন্য
        self.selected_student_id = None
        
        # ========== ১. হেডার সেকশন ==========
        header = ctk.CTkFrame(main_frame, fg_color="transparent")
        header.pack(fill="x", pady=(0, 15))
        
        # বাটন ফ্রেম - সব বাটন পাশাপাশি রাখার জন্য (ডান পাশে)
        button_frame = ctk.CTkFrame(header, fg_color="transparent")
        button_frame.pack(side="right")
        
        # Add Student বাটন (নীল) - প্রথমে (সবচেয়ে ডানে)
        ctk.CTkButton(
            button_frame, 
            text="+ Add Student", 
            fg_color="#3B82F6",  # নীল
            hover_color="#2563EB", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.add_student_popup
        ).pack(side="right", padx=5)
        
        # Delete বাটন (লাল)
        self.delete_btn = ctk.CTkButton(
            button_frame, 
            text="Delete", 
            fg_color="#EF4444",  # লাল
            hover_color="#B91C1C", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.delete_selected_student,
            state="disabled"  # প্রথমে ডিসেবল থাকবে
        )
        self.delete_btn.pack(side="right", padx=5)
        
        # Edit Student বাটন (কমলা)
        self.edit_btn = ctk.CTkButton(
            button_frame, 
            text="Edit Student", 
            fg_color="#F59E0B",  # কমলা
            hover_color="#D97706", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.edit_selected_student,
            state="disabled"  # প্রথমে ডিসেবল থাকবে
        )
        self.edit_btn.pack(side="right", padx=5)
        
        # Print Admission Form বাটন (সবুজ) - শেষে (সবচেয়ে বামে)
        ctk.CTkButton(
            button_frame, 
            text="Print Admission Form", 
            fg_color="#10B981",  # সবুজ
            hover_color="#059669", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.print_admission_form
        ).pack(side="right", padx=5)
        
        # ========== ২. সার্চ ও ফিল্টার সেকশন ==========
        control_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        control_frame.pack(fill="x", pady=(0, 15))
        
        # রিফ্রেশ বাটন (সবচেয়ে বামে)
        refresh_btn = ctk.CTkButton(
            control_frame,
            text="🔄 Refresh",
            command=self.refresh_students,
            fg_color="transparent",
            text_color=("gray20", "gray70"),
            hover_color=("#E5E7EB", "#2D2D2D"),
            font=("Inter", 12),
            width=90,
            height=35,
            corner_radius=6
        )
        refresh_btn.pack(side="left", padx=(0, 10))
        
        # ক্লাস ফিল্টার (Refresh এর ডানে)
        filter_frame = ctk.CTkFrame(control_frame, fg_color=("white", "#161B22"), corner_radius=10)
        filter_frame.pack(side="left")
        
        ctk.CTkLabel(
            filter_frame,
            text="Class:",
            font=("Inter", 13),
            text_color=("gray20", "gray70")
        ).pack(side="left", padx=(15, 5))
        
        self.class_filter = ctk.CTkComboBox(
            filter_frame,
            values=["All Classes", "Class 3", "Class 4", "Class 5", "Class 6", "Class 7", "Class 8", "Class 9", "Class 10"],
            width=120,
            height=35,
            fg_color=("white", "#0D1117"),
            button_color="#3B82F6",
            button_hover_color="#2563EB",
            dropdown_fg_color=("white", "#161B22"),
            dropdown_hover_color=("#E5E7EB", "#3B82F6"),
            font=("Inter", 12),
            corner_radius=6,
            command=self.filter_by_class
        )
        self.class_filter.pack(side="left", padx=(5, 15), pady=5)
        self.class_filter.set("All Classes")
        
        # সার্চ ফ্রেম (সবচেয়ে ডানে)
        search_frame = ctk.CTkFrame(control_frame, fg_color=("white", "#161B22"), corner_radius=10)
        search_frame.pack(side="right")
        
        # সার্চ বাটন (ছোট করে)
        search_btn = ctk.CTkButton(
            search_frame,
            text="🔍 Search",
            command=self.search_students,
            fg_color="#3B82F6",
            hover_color="#2563EB",
            width=70,
            height=32,
            font=("Inter", 12, "bold"),
            corner_radius=6
        )
        search_btn.pack(side="right", padx=(5, 10), pady=5)
        
        # সার্চ এন্ট্রি
        self.search_var = ctk.StringVar()
        search_entry = ctk.CTkEntry(
            search_frame,
            textvariable=self.search_var,
            placeholder_text="🔍 Search by Name, ID or Class...",
            width=250,  # একটু ছোট করা হয়েছে
            height=38,
            fg_color="transparent",
            border_width=0,
            font=("Inter", 13)
        )
        search_entry.pack(side="right", padx=(10, 5), pady=5)
        
        # ========== ৩. স্ট্যাটাস কার্ড (স্টুডেন্ট কাউন্ট) ==========
        stats_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        stats_frame.pack(fill="x", pady=(0, 15))
        
        # ডাটাবেজ থেকে কাউন্ট আনা
        conn = sqlite3.connect(DB_PATH, timeout=5)
        cur = conn.cursor()
        total = cur.execute("SELECT COUNT(*) FROM students").fetchone()[0] or 0
        active = cur.execute("SELECT COUNT(*) FROM students WHERE status='Active'").fetchone()[0] or 0
        inactive = total - active
        conn.close()
        
        # স্ট্যাটাস কার্ড তৈরির ফাংশন
        def create_stat_card(parent, title, value, color, icon):
            card = ctk.CTkFrame(parent, fg_color=("white", "#161B22"), corner_radius=12, width=180, height=80)
            card.pack(side="left", padx=(0, 12))
            card.pack_propagate(False)
            
            icon_frame = ctk.CTkFrame(card, fg_color="transparent")
            icon_frame.pack(fill="x", padx=12, pady=(10, 0))
            
            ctk.CTkLabel(icon_frame, text=icon, font=("Inter", 20), text_color=color).pack(side="left")
            ctk.CTkLabel(icon_frame, text=title, font=("Inter", 12), text_color=("gray20", "gray70")).pack(side="left", padx=(5, 0))
            
            ctk.CTkLabel(
                card, 
                text=str(value), 
                font=("Inter", 22, "bold"), 
                text_color=color
            ).pack(anchor="w", padx=12, pady=(0, 8))
        
        create_stat_card(stats_frame, "Total Students", total, "#3B82F6", "📊")
        create_stat_card(stats_frame, "Active Students", active, "#10B981", "✅")
        create_stat_card(stats_frame, "Inactive Students", inactive, "#EF4444", "⏸️")
        
        # ========== ৪. স্টুডেন্ট টেবিল ==========
        self.student_table_container = ctk.CTkFrame(
            main_frame, 
            fg_color=("white", "#161B22"), 
            border_color=("#D1D5DB", "#F3F4F6"), 
            border_width=2, 
            corner_radius=15
        )
        self.student_table_container.pack(fill="both", expand=True, padx=2, pady=5)
        
        # Treeview স্টাইল কনফিগারেশন
        style = ttk.Style()
        style.theme_use("clam")
        
        if ctk.get_appearance_mode() == "Dark":
            style.configure("Treeview", 
                        background="#161B22", 
                        foreground="white", 
                        fieldbackground="#161B22", 
                        borderwidth=0,
                        rowheight=35,
                        font=("Inter", 11))
            style.configure("Treeview.Heading", 
                        background="#0D1117", 
                        foreground="white", 
                        relief="flat",
                        font=("Inter", 12, "bold"))
            style.map("Treeview", 
                    background=[("selected", "#3B82F6")],
                    foreground=[("selected", "white")])
        else:
            style.configure("Treeview", 
                        background="white", 
                        foreground="black", 
                        fieldbackground="white", 
                        borderwidth=0,
                        rowheight=35,
                        font=("Inter", 11))
            style.configure("Treeview.Heading", 
                        background="#F3F4F6", 
                        foreground="black", 
                        relief="flat",
                        font=("Inter", 12, "bold"))
            style.map("Treeview", 
                    background=[("selected", "#3B82F6")],
                    foreground=[("selected", "white")])
        
        # টেবিল তৈরি
        columns = ("ID", "Name", "Class", "Father Name", "Phone", "Status")
        self.tree = ttk.Treeview(self.student_table_container, columns=columns, show="headings", height=18)
        
        # কলাম কনফিগারেশন
        col_widths = [100, 200, 80, 180, 150, 100]
        for col, width in zip(columns, col_widths):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=width, anchor="center")
        
        # সিলেকশন ইভেন্ট
        self.tree.bind("<<TreeviewSelect>>", self.on_student_select)
        
        # ডাবল ক্লিক ইভেন্ট
        self.tree.bind("<Double-1>", self.on_student_double_click)
        
        # স্ক্রলবার
        vsb = ttk.Scrollbar(self.student_table_container, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        
        # গ্রিডে বসানো
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        vsb.grid(row=0, column=1, sticky="ns")
        
        self.student_table_container.grid_rowconfigure(0, weight=1)
        self.student_table_container.grid_columnconfigure(0, weight=1)
        
        # ডাটা লোড করা
        self.refresh_student_table()
        
        # ========== ৫. ফিল্টার ও সার্চের জন্য ফাংশন ==========
        search_entry.bind("<Return>", lambda event: self.search_students())

    def on_student_select(self, event):
        """Treeview-এ স্টুডেন্ট সিলেক্ট করলে কল হবে"""
        selected = self.tree.selection()
        if selected:
            self.selected_student_id = selected[0]  # প্রথম সিলেক্টেড আইটেমের ID
            self.edit_btn.configure(state="normal")
            self.delete_btn.configure(state="normal")
            # ইউনিকোড ইমোজি বাদ দিয়ে সাধারণ টেক্সট প্রিন্ট করুন
            print(f"Selected student: {self.selected_student_id}")  # ✅ ইমোজি সরানো হয়েছে
        else:
            self.selected_student_id = None
            self.edit_btn.configure(state="disabled")
            self.delete_btn.configure(state="disabled")

    def on_student_double_click(self, event):
        """স্টুডেন্টে ডাবল ক্লিক করলে কল হবে"""
        selected = self.tree.selection()
        if selected:
            student_id = selected[0]
            self.edit_student_popup(student_id)

    def edit_selected_student(self):
        """সিলেক্টেড স্টুডেন্ট এডিট করো"""
        print(f"Edit button clicked. Selected ID: {self.selected_student_id}")  # ডিবাগিং
        if self.selected_student_id:
            self.edit_student_popup(self.selected_student_id)
        else:
            messagebox.showwarning("Warning", "Please select a student first!")

    def delete_selected_student(self):
        """সিলেক্টেড স্টুডেন্ট ডিলিট করো"""
        if not self.selected_student_id:
            messagebox.showwarning("Warning", "Please select a student first!")
            return
        
        # কনফার্মেশন
        result = messagebox.askyesno("Confirm Delete", 
                                    f"Are you sure you want to delete student ID: {self.selected_student_id}?\nThis action cannot be undone!")
        
        if result:
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                # প্রথমে ফিনান্স রেকর্ড ডিলিট (foreign key constraint থাকলে)
                cursor.execute("DELETE FROM finance WHERE student_id=?", (self.selected_student_id,))
                
                # তারপর স্টুডেন্ট ডিলিট
                cursor.execute("DELETE FROM students WHERE id=?", (self.selected_student_id,))
                
                conn.commit()
                conn.close()
                
                messagebox.showinfo("✅ Success", f"Student {self.selected_student_id} deleted successfully!")
                
                # পেজ রিফ্রেশ
                self.show_students()
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete student: {str(e)}")

    def search_students(self):
        """স্টুডেন্ট সার্চ"""
        search_term = self.search_var.get().strip()
        if not search_term:
            self.refresh_student_table()
            return
        
        # টেবিল ক্লিয়ার
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        # সার্চ করা
        conn = sqlite3.connect(DB_PATH, timeout=5)
        query = """SELECT id, name, class, father, phone, status FROM students 
                WHERE name LIKE ? OR id LIKE ? OR class LIKE ? ORDER BY name"""
        search_pattern = f"%{search_term}%"
        students = conn.execute(query, (search_pattern, search_pattern, search_pattern)).fetchall()
        conn.close()
        
        for student in students:
            self.tree.insert("", "end", iid=student[0], values=student)

    def filter_by_class(self, selected_class):
        """ক্লাস অনুযায়ী ফিল্টার"""
        if selected_class == "All Classes":
            self.refresh_student_table()
            return
        
        # টেবিল ক্লিয়ার
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        # ফিল্টার করা
        conn = sqlite3.connect(DB_PATH, timeout=5)
        students = conn.execute("SELECT id, name, class, father, phone, status FROM students WHERE class LIKE ? ORDER BY name", 
                            (f"%{selected_class}%",)).fetchall()
        conn.close()
        
        for student in students:
            self.tree.insert("", "end", iid=student[0], values=student)

    def refresh_students(self):
        """রিফ্রেশ বাটনের ফাংশন"""
        self.search_var.set("")
        self.class_filter.set("All Classes")
        self.refresh_student_table()
        self.edit_btn.configure(state="disabled")
        self.delete_btn.configure(state="disabled")
        self.selected_student_id = None

    def refresh_student_table(self):
        """টেবিল রিফ্রেশ করার মূল ফাংশন (iid সহ)"""
        # পুরোনো ডাটা ক্লিয়ার
        for r in self.tree.get_children(): 
            self.tree.delete(r)
        
        # ফিল্টার অনুযায়ী কোয়েরি
        conn = sqlite3.connect(DB_PATH, timeout=5)
        cur = conn.cursor()
        
        selected_class = self.class_filter.get()
        search_text = self.search_var.get().strip()
        
        query = "SELECT id, name, class, father, phone, status FROM students"
        params = []
        
        conditions = []
        if selected_class != "All Classes":
            conditions.append("class LIKE ?")
            params.append(f"%{selected_class}%")
        
        if search_text:
            conditions.append("(name LIKE ? OR id LIKE ? OR class LIKE ?)")
            params.extend([f"%{search_text}%", f"%{search_text}%", f"%{search_text}%"])
        
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        
        # ✅ আইডি অনুযায়ী ক্রমানুসারে সাজানো (chronological order)
        query += " ORDER BY CAST(id AS INTEGER), name"  # id কে integer এ convert করে sort করা
        
        data = cur.execute(query, params).fetchall()
        conn.close()
        
        # টেবিলে ডাটা যোগ (iid হিসেবে student ID সেট করা হচ্ছে)
        for d in data:
            student_id = d[0]  # প্রথম কলাম হলো ID
            # iid=student_id যোগ করা হয়েছে - এটি সবচেয়ে গুরুত্বপূর্ণ
            self.tree.insert("", "end", iid=student_id, values=d)
            print(f"Added student: {student_id} - {d[1]}")  # ডিবাগিং
        
        # সিলেকশন ক্লিয়ার
        self.selected_student_id = None
        if hasattr(self, 'edit_btn') and self.edit_btn:
            self.edit_btn.configure(state="disabled")
        if hasattr(self, 'delete_btn') and self.delete_btn:
            self.delete_btn.configure(state="disabled")

    def add_student_popup(self):
        """স্টুডেন্ট অ্যাডমিশন ফর্ম - minimize/maximize বাটন সহ"""
        popup = ctk.CTkToplevel(self)
        popup.title("📝 New Student Admission")
        popup.geometry("800x620")
        
        # minimize/maximize বাটন দেখানোর জন্য
        popup.resizable(True, True)
        
        # সেন্টার পজিশন
        popup.update_idletasks()
        x = (popup.winfo_screenwidth() // 2) - (800 // 2)
        y = (popup.winfo_screenheight() // 2) - (620 // 2)
        popup.geometry(f"+{x}+{y}")
        
        # শুধু প্রয়োজনীয় সেটিংস
        popup.focus_set()
        popup.grab_set()  # এটি রাখছি কিন্তু minimize করার আগে রিলিজ করব
        
        # minimize বাটন কাজ করার জন্য grab_release
        def on_minimize():
            popup.grab_release()
            popup.iconify()  # মিনিমাইজ
        
        # popup.protocol("WM_MINIMIZE_WINDOW", on_minimize)  # কিছু প্ল্যাটফর্মে কাজ নাও করতে পারে
        
        # ========== হেডার সেকশন ==========
        header_frame = ctk.CTkFrame(popup, fg_color="#1E40AF", height=45, corner_radius=0)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)
        
        ctk.CTkLabel(
            header_frame, 
            text="📋 Student Admission Form", 
            font=("Inter", 18, "bold"), 
            text_color="white"
        ).pack(pady=10)
        
        # ========== মেইন কন্টেন্ট ==========
        main_frame = ctk.CTkFrame(popup, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=25, pady=10)
        
        # দুই কলামের গ্রিড
        form_grid = ctk.CTkFrame(main_frame, fg_color="transparent")
        form_grid.pack(fill="x")
        
        # বাম কলাম
        left_col = ctk.CTkFrame(form_grid, fg_color="transparent")
        left_col.pack(side="left", fill="both", expand=True, padx=(0, 10))
        
        # ডান কলাম
        right_col = ctk.CTkFrame(form_grid, fg_color="transparent")
        right_col.pack(side="right", fill="both", expand=True)
        
        entries = {}
        
        # ========== বাম কলাম ==========
        
        # Student ID
        id_frame = ctk.CTkFrame(left_col, fg_color="transparent")
        id_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            id_frame, 
            text="🆔 Student ID", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        id_entry = ctk.CTkEntry(
            id_frame,
            placeholder_text="e.g., S1001",
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        id_entry.pack(fill="x", pady=(1, 0))
        entries['id'] = id_entry
        
        # Full Name
        name_frame = ctk.CTkFrame(left_col, fg_color="transparent")
        name_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            name_frame, 
            text="👤 Full Name", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        name_entry = ctk.CTkEntry(
            name_frame,
            placeholder_text="Enter full name",
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        name_entry.pack(fill="x", pady=(1, 0))
        entries['name'] = name_entry
        
        # Father's Name
        father_frame = ctk.CTkFrame(left_col, fg_color="transparent")
        father_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            father_frame, 
            text="👨 Father's Name", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        father_entry = ctk.CTkEntry(
            father_frame,
            placeholder_text="Father's name",
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        father_entry.pack(fill="x", pady=(1, 0))
        entries['father'] = father_entry
        
        # Mother's Name
        mother_frame = ctk.CTkFrame(left_col, fg_color="transparent")
        mother_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            mother_frame, 
            text="👩 Mother's Name", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        mother_entry = ctk.CTkEntry(
            mother_frame,
            placeholder_text="Mother's name",
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        mother_entry.pack(fill="x", pady=(1, 0))
        entries['mother'] = mother_entry
        
        # Phone Number
        phone_frame = ctk.CTkFrame(left_col, fg_color="transparent")
        phone_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            phone_frame, 
            text="📞 Phone", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        phone_entry = ctk.CTkEntry(
            phone_frame,
            placeholder_text="01XXXXXXXXX",
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        phone_entry.pack(fill="x", pady=(1, 0))
        entries['phone'] = phone_entry
        
        # ========== ডান কলাম ==========
        
        # ক্লাস ড্রপডাউন
        class_frame = ctk.CTkFrame(right_col, fg_color="transparent")
        class_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            class_frame, 
            text="📚 Class", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        class_options = ["Class 3", "Class 4", "Class 5", "Class 6", "Class 7", "Class 8", "Class 9", "Class 10"]
        
        class_combo = ctk.CTkComboBox(
            class_frame,
            values=class_options,
            width=320,
            height=28,
            font=("Inter", 10),
            dropdown_font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color=("#3B82F6", "#3B82F6"),
            state="normal"
        )
        class_combo.pack(fill="x", pady=(1, 0))
        class_combo.set("Class 3")
        entries['class'] = class_combo
        
        # Join Date - ক্যালেন্ডার যোগ করা হলো
        join_frame = ctk.CTkFrame(right_col, fg_color="transparent")
        join_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            join_frame, 
            text="📅 Join Date", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        # ✅ DateEntry ক্যালেন্ডার
        from tkcalendar import DateEntry
        import tkinter as tk
        
        join_date_picker = DateEntry(
            join_frame,
            width=15,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd',
            font=("Inter", 10)
        )
        join_date_picker.pack(fill="x", pady=(1, 0))
        entries['join_date'] = join_date_picker
        
        # Status
        status_frame = ctk.CTkFrame(right_col, fg_color="transparent")
        status_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            status_frame, 
            text="⚡ Status", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        status_combo = ctk.CTkComboBox(
            status_frame,
            values=["Active", "Inactive"],
            width=320,
            height=28,
            font=("Inter", 10),
            dropdown_font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color=("#3B82F6", "#3B82F6"),
            state="normal"
        )
        status_combo.pack(fill="x", pady=(1, 0))
        status_combo.set("Active")
        entries['status'] = status_combo
        
        # Date of Birth - ক্যালেন্ডার যোগ করা হলো
        dob_frame = ctk.CTkFrame(right_col, fg_color="transparent")
        dob_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            dob_frame, 
            text="🎂 Date of Birth", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        # ✅ DateEntry ক্যালেন্ডার
        from tkcalendar import DateEntry
        
        dob_date_picker = DateEntry(
            dob_frame,
            width=15,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd',
            font=("Inter", 10)
        )
        dob_date_picker.pack(fill="x", pady=(1, 0))
        entries['dob'] = dob_date_picker
        
        # Address
        address_frame = ctk.CTkFrame(right_col, fg_color="transparent")
        address_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            address_frame, 
            text="🏠 Address", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        address_entry = ctk.CTkEntry(
            address_frame,
            placeholder_text="Full address",
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        address_entry.pack(fill="x", pady=(1, 0))
        entries['address'] = address_entry
        
        # ========== অপশনাল সেকশন ==========
        optional_frame = ctk.CTkFrame(main_frame, fg_color=("gray95", "gray25"), corner_radius=6)
        optional_frame.pack(fill="x", pady=8)
        
        ctk.CTkLabel(
            optional_frame, 
            text="📌 Additional Info (Optional)", 
            font=("Inter", 12, "bold"), 
            text_color=("gray30", "gray60")
        ).pack(anchor="w", padx=10, pady=(5, 2))
        
        # Emergency Contact
        emergency_frame = ctk.CTkFrame(optional_frame, fg_color="transparent")
        emergency_frame.pack(fill="x", padx=10, pady=2)
        
        ctk.CTkLabel(
            emergency_frame, 
            text="Emergency Contact:", 
            font=("Inter", 10), 
            text_color=("gray40", "gray50")
        ).pack(anchor="w")
        
        emergency_entry = ctk.CTkEntry(
            emergency_frame,
            placeholder_text="Alternative phone",
            width=320,
            height=26,
            font=("Inter", 9),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        emergency_entry.pack(fill="x", pady=(2, 0))
        entries['emergency'] = emergency_entry
        
        # Blood Group
        blood_frame = ctk.CTkFrame(optional_frame, fg_color="transparent")
        blood_frame.pack(fill="x", padx=10, pady=(2, 5))
        
        ctk.CTkLabel(
            blood_frame, 
            text="Blood Group:", 
            font=("Inter", 10), 
            text_color=("gray40", "gray50")
        ).pack(anchor="w")
        
        blood_combo = ctk.CTkComboBox(
            blood_frame,
            values=["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "Not Specified"],
            width=320,
            height=26,
            font=("Inter", 9),
            dropdown_font=("Inter", 9),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color=("#3B82F6", "#3B82F6"),
            state="normal"
        )
        blood_combo.pack(fill="x", pady=(2, 0))
        blood_combo.set("Not Specified")
        entries['blood_group'] = blood_combo
        
        # ========== বাটন সেকশন ==========
        button_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        button_frame.pack(fill="x", pady=(8, 5))

        def save_student():
            if not entries['id'].get().strip():
                messagebox.showwarning("Warning", "Student ID is required!")
                entries['id'].focus()
                return
            
            if not entries['name'].get().strip():
                messagebox.showwarning("Warning", "Student name is required!")
                entries['name'].focus()
                return
            
            if entries['class'].get() == "Select Class" or not entries['class'].get().strip():
                messagebox.showwarning("Warning", "Please select a class!")
                entries['class'].focus()
                return
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                cursor.execute("""INSERT INTO students 
                    (id, name, class, status, father, mother, phone, address, join_date) 
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (entries['id'].get().strip(),
                    entries['name'].get().strip(),
                    entries['class'].get(),
                    entries['status'].get(),
                    entries['father'].get().strip(),
                    entries['mother'].get().strip(),
                    entries['phone'].get().strip(),
                    entries['address'].get().strip(),
                    entries['join_date'].get()))  # ✅ .strip() সরানো হয়েছে
                
                conn.commit()
                conn.close()
                
                messagebox.showinfo("✅ Success", f"Student {entries['name'].get()} added successfully!\nID: {entries['id'].get()}")
                popup.destroy()
                
                # ✅ স্টুডেন্ট পেজ রিফ্রেশ করুন (ড্যাশবোর্ডে না গিয়ে)
                self.show_students()  # এই লাইনটি পরিবর্তন করা হয়েছে
                    
            except sqlite3.IntegrityError:
                messagebox.showerror("Error", f"Student ID '{entries['id'].get()}' already exists!")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to add student: {str(e)}")

        # সেভ বাটন
        save_btn = ctk.CTkButton(
            button_frame,
            text="💾 Save Student",
            command=save_student,
            width=160,
            height=35,
            font=("Inter", 12, "bold"),
            fg_color="#10B981",
            hover_color="#059669",
            corner_radius=5
        )
        save_btn.pack(side="left", padx=(0, 5))

        def clear_form():
            for key, entry in entries.items():
                if key == 'status':
                    entry.set("Active")
                elif key == 'class':
                    entry.set("Class 3")
                elif key == 'blood_group':
                    entry.set("Not Specified")
                elif key == 'join_date':
                    # DateEntry-এর জন্য বিশেষ হ্যান্ডলিং
                    from datetime import datetime
                    entry.delete(0, 'end')
                    entry.insert(0, datetime.now().strftime("%Y-%m-%d"))
                elif hasattr(entry, 'delete'):
                    entry.delete(0, 'end')

        clear_btn = ctk.CTkButton(
            button_frame,
            text="🔄 Clear",
            command=clear_form,
            width=70,
            height=35,
            font=("Inter", 10),
            fg_color="transparent",
            border_width=1,
            border_color=("#E5E7EB", "#404040"),
            text_color=("gray30", "gray60"),
            hover_color=("#E5E7EB", "#404040"),  # ← পরিবর্তন করা হয়েছে
            corner_radius=5
        )
        clear_btn.pack(side="left")

        cancel_btn = ctk.CTkButton(
            button_frame,
            text="✖ Cancel",
            command=popup.destroy,
            width=70,
            height=35,
            font=("Inter", 10),
            fg_color="transparent",
            border_width=1,
            border_color="#EF4444",
            text_color="#EF4444",
            hover_color="#FFE5E5",  # ← পরিবর্তন করা হয়েছে (#EF444420 এর পরিবর্তে)
            corner_radius=5
        )
        cancel_btn.pack(side="right")
        
    def edit_student_popup(self, student_id):
        """স্টুডেন্ট তথ্য সম্পাদনা ফর্ম - আধুনিক UI"""
        print(f"Opening edit popup for student ID: {student_id}")  # ডিবাগিং
        
        # স্টুডেন্টের তথ্য ডাটাবেজ থেকে নিয়ে আসা
        conn = sqlite3.connect(DB_PATH, timeout=5)
        student_data = conn.execute("SELECT * FROM students WHERE id=?", (student_id,)).fetchone()
        conn.close()
        
        if not student_data:
            messagebox.showerror("Error", f"Student not found with ID: {student_id}")
            print(f"ERROR: Student not found with ID: {student_id}")  # ডিবাগিং
            return
        
        popup = ctk.CTkToplevel(self)
        popup.title(f"✏️ Edit Student - {student_data[1]}")  # নাম সহ টাইটেল
        popup.geometry("800x620")
        popup.resizable(True, True)
        
        # সেন্টার পজিশন
        popup.update_idletasks()
        x = (popup.winfo_screenwidth() // 2) - (800 // 2)
        y = (popup.winfo_screenheight() // 2) - (620 // 2)
        popup.geometry(f"+{x}+{y}")
        
        # মডাল behaviour
        popup.grab_set()
        popup.focus_set()
        
        # ========== হেডার সেকশন ==========
        header_frame = ctk.CTkFrame(popup, fg_color="#3B82F6", height=45, corner_radius=0)  # নীল রঙ
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)
        
        ctk.CTkLabel(
            header_frame, 
            text=f"✏️ Edit Student - {student_data[1]}", 
            font=("Inter", 18, "bold"), 
            text_color="white"
        ).pack(pady=10)
        
        # ========== মেইন কন্টেন্ট ==========
        main_frame = ctk.CTkFrame(popup, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=25, pady=10)
        
        # দুই কলামের গ্রিড
        form_grid = ctk.CTkFrame(main_frame, fg_color="transparent")
        form_grid.pack(fill="x")
        
        # বাম কলাম
        left_col = ctk.CTkFrame(form_grid, fg_color="transparent")
        left_col.pack(side="left", fill="both", expand=True, padx=(0, 10))
        
        # ডান কলাম
        right_col = ctk.CTkFrame(form_grid, fg_color="transparent")
        right_col.pack(side="right", fill="both", expand=True)
        
        entries = {}
        
        # ========== বাম কলাম ==========
        
        # Student ID (read-only)
        id_frame = ctk.CTkFrame(left_col, fg_color="transparent")
        id_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            id_frame, 
            text="🆔 Student ID", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        id_label = ctk.CTkLabel(
            id_frame,
            text=student_data[0],  # ID
            font=("Inter", 12, "bold"),
            text_color="#3B82F6",
            anchor="w"
        )
        id_label.pack(fill="x", pady=(1, 0))
        entries['id'] = student_data[0]  # স্টোর করে রাখি
        
        # Full Name
        name_frame = ctk.CTkFrame(left_col, fg_color="transparent")
        name_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            name_frame, 
            text="👤 Full Name", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        name_entry = ctk.CTkEntry(
            name_frame,
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        name_entry.pack(fill="x", pady=(1, 0))
        name_entry.insert(0, student_data[1])  # Name
        entries['name'] = name_entry
        
        # Father's Name
        father_frame = ctk.CTkFrame(left_col, fg_color="transparent")
        father_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            father_frame, 
            text="👨 Father's Name", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        father_entry = ctk.CTkEntry(
            father_frame,
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        father_entry.pack(fill="x", pady=(1, 0))
        father_entry.insert(0, student_data[4] or "")  # Father
        entries['father'] = father_entry
        
        # Mother's Name
        mother_frame = ctk.CTkFrame(left_col, fg_color="transparent")
        mother_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            mother_frame, 
            text="👩 Mother's Name", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        mother_entry = ctk.CTkEntry(
            mother_frame,
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        mother_entry.pack(fill="x", pady=(1, 0))
        mother_entry.insert(0, student_data[5] or "")  # Mother
        entries['mother'] = mother_entry
        
        # Phone Number
        phone_frame = ctk.CTkFrame(left_col, fg_color="transparent")
        phone_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            phone_frame, 
            text="📞 Phone", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        phone_entry = ctk.CTkEntry(
            phone_frame,
            placeholder_text="01XXXXXXXXX",
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        phone_entry.pack(fill="x", pady=(1, 0))
        phone_entry.insert(0, student_data[6] or "")  # Phone
        entries['phone'] = phone_entry
        
        # ========== ডান কলাম ==========
        
        # Class ড্রপডাউন
        class_frame = ctk.CTkFrame(right_col, fg_color="transparent")
        class_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            class_frame, 
            text="📚 Class", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        class_options = ["Class 3", "Class 4", "Class 5", "Class 6", "Class 7", "Class 8", "Class 9", "Class 10"]
        
        class_combo = ctk.CTkComboBox(
            class_frame,
            values=class_options,
            width=320,
            height=28,
            font=("Inter", 10),
            dropdown_font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color=("#3B82F6", "#3B82F6"),
            state="normal"
        )
        class_combo.pack(fill="x", pady=(1, 0))
        class_combo.set(student_data[2] or "Class 3")  # Class
        entries['class'] = class_combo
        
        # Join Date
        join_frame = ctk.CTkFrame(right_col, fg_color="transparent")
        join_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            join_frame, 
            text="📅 Join Date", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        join_entry = ctk.CTkEntry(
            join_frame,
            placeholder_text="YYYY-MM-DD",
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        join_entry.pack(fill="x", pady=(1, 0))
        join_entry.insert(0, student_data[8] or "")  # Join Date
        entries['join_date'] = join_entry
        
        # Status
        status_frame = ctk.CTkFrame(right_col, fg_color="transparent")
        status_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            status_frame, 
            text="⚡ Status", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        status_combo = ctk.CTkComboBox(
            status_frame,
            values=["Active", "Inactive"],
            width=320,
            height=28,
            font=("Inter", 10),
            dropdown_font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color=("#3B82F6", "#3B82F6"),
            state="normal"
        )
        status_combo.pack(fill="x", pady=(1, 0))
        status_combo.set(student_data[3] or "Active")  # Status
        entries['status'] = status_combo
        
        # Date of Birth - ক্যালেন্ডার যোগ করা হলো
        dob_frame = ctk.CTkFrame(right_col, fg_color="transparent")
        dob_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            dob_frame, 
            text="🎂 Date of Birth", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        # ✅ DateEntry ক্যালেন্ডার
        from tkcalendar import DateEntry
        
        dob_date_picker = DateEntry(
            dob_frame,
            width=15,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd',
            font=("Inter", 10)
        )
        dob_date_picker.pack(fill="x", pady=(1, 0))
        
        # যদি ডাটাবেজে dob থাকে তাহলে সেট করুন
        if len(student_data) > 9 and student_data[9]:
            dob_date_picker.delete(0, 'end')
            dob_date_picker.insert(0, student_data[9])
        
        entries['dob'] = dob_date_picker
        
        # Address
        address_frame = ctk.CTkFrame(right_col, fg_color="transparent")
        address_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(
            address_frame, 
            text="🏠 Address", 
            font=("Inter", 11, "bold"), 
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        address_entry = ctk.CTkEntry(
            address_frame,
            placeholder_text="Full address",
            width=320,
            height=28,
            font=("Inter", 10),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        address_entry.pack(fill="x", pady=(1, 0))
        address_entry.insert(0, student_data[7] or "")  # Address
        entries['address'] = address_entry
        
        # ========== অপশনাল সেকশন ==========
        optional_frame = ctk.CTkFrame(main_frame, fg_color=("gray95", "gray25"), corner_radius=6)
        optional_frame.pack(fill="x", pady=8)
        
        ctk.CTkLabel(
            optional_frame, 
            text="📌 Additional Info (Optional)", 
            font=("Inter", 12, "bold"), 
            text_color=("gray30", "gray60")
        ).pack(anchor="w", padx=10, pady=(5, 2))
        
        # Emergency Contact
        emergency_frame = ctk.CTkFrame(optional_frame, fg_color="transparent")
        emergency_frame.pack(fill="x", padx=10, pady=2)
        
        ctk.CTkLabel(
            emergency_frame, 
            text="Emergency Contact:", 
            font=("Inter", 10), 
            text_color=("gray40", "gray50")
        ).pack(anchor="w")
        
        emergency_entry = ctk.CTkEntry(
            emergency_frame,
            placeholder_text="Alternative phone",
            width=320,
            height=26,
            font=("Inter", 9),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        emergency_entry.pack(fill="x", pady=(2, 0))
        entries['emergency'] = emergency_entry
        
        # Blood Group
        blood_frame = ctk.CTkFrame(optional_frame, fg_color="transparent")
        blood_frame.pack(fill="x", padx=10, pady=(2, 5))
        
        ctk.CTkLabel(
            blood_frame, 
            text="Blood Group:", 
            font=("Inter", 10), 
            text_color=("gray40", "gray50")
        ).pack(anchor="w")
        
        blood_combo = ctk.CTkComboBox(
            blood_frame,
            values=["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "Not Specified"],
            width=320,
            height=26,
            font=("Inter", 9),
            dropdown_font=("Inter", 9),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color=("#3B82F6", "#3B82F6"),
            state="normal"
        )
        blood_combo.pack(fill="x", pady=(2, 0))
        blood_combo.set("Not Specified")
        entries['blood_group'] = blood_combo
        
        # ========== বাটন সেকশন ==========
        button_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        button_frame.pack(fill="x", pady=(8, 5))
        
        def update_student():
            # ভ্যালিডেশন
            if not entries['name'].get().strip():
                messagebox.showwarning("Warning", "Student name is required!")
                entries['name'].focus()
                return
            
            if entries['class'].get() == "Select Class" or not entries['class'].get().strip():
                messagebox.showwarning("Warning", "Please select a class!")
                entries['class'].focus()
                return
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                cursor.execute("""UPDATE students SET 
                    name=?, class=?, status=?, father=?, mother=?, phone=?, address=?, join_date=?
                    WHERE id=?""",
                    (entries['name'].get().strip(),
                    entries['class'].get(),
                    entries['status'].get(),
                    entries['father'].get().strip(),
                    entries['mother'].get().strip(),
                    entries['phone'].get().strip(),
                    entries['address'].get().strip(),
                    entries['join_date'].get().strip(),
                    entries['id']))  # WHERE id=?
                
                conn.commit()
                conn.close()
                
                messagebox.showinfo("✅ Success", f"Student {entries['name'].get()} updated successfully!")
                popup.destroy()
                
                # স্টুডেন্ট পেজ রিফ্রেশ করুন (ড্যাশবোর্ডে না গিয়ে)
                self.show_students()  # সরাসরি show_students কল করুন
                    
            except Exception as e:
                messagebox.showerror("Error", f"Failed to update student: {str(e)}")
        
        # আপডেট বাটন
        update_btn = ctk.CTkButton(
            button_frame,
            text="💾 Update Student",
            command=update_student,
            width=160,
            height=35,
            font=("Inter", 12, "bold"),
            fg_color="#3B82F6",  # নীল রঙ
            hover_color="#2563EB",
            corner_radius=5
        )
        update_btn.pack(side="left", padx=(0, 5))
        
        # রিসেট বাটন (আসল মানে ফিরিয়ে আনা)
        def reset_form():
            name_entry.delete(0, 'end')
            name_entry.insert(0, student_data[1])
            
            father_entry.delete(0, 'end')
            father_entry.insert(0, student_data[4] or "")
            
            mother_entry.delete(0, 'end')
            mother_entry.insert(0, student_data[5] or "")
            
            phone_entry.delete(0, 'end')
            phone_entry.insert(0, student_data[6] or "")
            
            class_combo.set(student_data[2] or "Class 3")
            
            join_entry.delete(0, 'end')
            join_entry.insert(0, student_data[8] or "")
            
            status_combo.set(student_data[3] or "Active")
            
            address_entry.delete(0, 'end')
            address_entry.insert(0, student_data[7] or "")
            
            # ✅ Date of Birth রিসেট
            dob_date_picker.delete(0, 'end')
            if len(student_data) > 9 and student_data[9]:
                dob_date_picker.insert(0, student_data[9])
            
            blood_combo.set("Not Specified")
            emergency_entry.delete(0, 'end')
        
        reset_btn = ctk.CTkButton(
            button_frame,
            text="🔄 Reset",
            command=reset_form,
            width=70,
            height=35,
            font=("Inter", 10),
            fg_color="transparent",
            border_width=1,
            border_color=("#E5E7EB", "#404040"),
            text_color=("gray30", "gray60"),
            hover_color=("#E5E7EB", "#404040"),
            corner_radius=5
        )
        reset_btn.pack(side="left")
        
        cancel_btn = ctk.CTkButton(
            button_frame,
            text="✖ Cancel",
            command=popup.destroy,
            width=70,
            height=35,
            font=("Inter", 10),
            fg_color="transparent",
            border_width=1,
            border_color="#EF4444",
            text_color="#EF4444",
            hover_color="#FFE5E5",
            corner_radius=5
        )
        cancel_btn.pack(side="right")

    def print_admission_form(self):
        """স্টুডেন্ট অ্যাডমিশন ফর্ম প্রিন্ট - Emergency Contact ও Blood Group সহ (এক পৃষ্ঠায়)"""
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Selection Error", "❌ Please select a student first")
            return
            
        sid = self.tree.item(sel[0])['values'][0]
        
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib import colors
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.units import inch
            from reportlab.pdfgen import canvas
        except ImportError:
            messagebox.showerror("Library Missing", "Please install reportlab first!\nRun: pip install reportlab")
            return
        
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            
            # স্টুডেন্টের বেসিক তথ্য
            s = conn.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
            
            # Emergency Contact ও Blood Group আলাদাভাবে আনার চেষ্টা
            emergency_contact = "Not Provided"
            blood_group = "Not Specified"
            
            try:
                # যদি emergency_contact এবং blood_group কলাম থাকে
                emergency_info = conn.execute("SELECT emergency_contact, blood_group FROM students WHERE id=?", (sid,)).fetchone()
                if emergency_info:
                    emergency_contact = emergency_info[0] if emergency_info[0] else "Not Provided"
                    blood_group = emergency_info[1] if emergency_info[1] else "Not Specified"
            except:
                # কলাম না থাকলে ডিফল্ট মান রাখব
                pass
            
            # স্কুলের তথ্য
            info = conn.execute("SELECT name, address, contact FROM school_info WHERE id=1").fetchone()
            conn.close()

            n, ad, co = info if info else ("Zayaanify Coaching", "Dhaka", "01XXXXXXXXX")

            # Reports ফোল্ডার তৈরি (যদি না থাকে)
            reports_dir = get_reports_dir()
            
            # ফাইল পাথ নির্ধারণ
            file_path = os.path.join(reports_dir, f"Admission_Form_{sid}.pdf")
            
            # PDF ডকুমেন্ট তৈরি - মার্জিন কমানো হয়েছে
            doc = SimpleDocTemplate(
                file_path, 
                pagesize=A4,
                topMargin=0.35*inch,
                bottomMargin=0.3*inch,
                leftMargin=0.4*inch,
                rightMargin=0.4*inch
            )
            elements = []
            styles = getSampleStyleSheet()
            
            # কাস্টম স্টাইল
            title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], fontSize=16, textColor=colors.HexColor("#1E40AF"), alignment=1, spaceAfter=4)
            subtitle_style = ParagraphStyle('SubtitleStyle', parent=styles['Normal'], fontSize=9, textColor=colors.grey, alignment=1, spaceAfter=6)
            heading_style = ParagraphStyle('HeadingStyle', parent=styles['Heading2'], fontSize=14, textColor=colors.HexColor("#1E40AF"), alignment=1, spaceAfter=6)
            normal_style = ParagraphStyle('NormalStyle', parent=styles['Normal'], fontSize=9, spaceAfter=2)
            small_style = ParagraphStyle('SmallStyle', parent=styles['Normal'], fontSize=8, textColor=colors.grey)
            
            # ========== অফিস কপি ==========
            elements.append(Paragraph("OFFICE COPY", subtitle_style))
            elements.append(Spacer(1, 2))
            
            # স্কুলের তথ্য
            elements.append(Paragraph(n.upper(), title_style))
            elements.append(Paragraph(f"{ad} | {co}", subtitle_style))
            elements.append(Spacer(1, 3))
            
            elements.append(Paragraph("STUDENT ADMISSION FORM", heading_style))
            elements.append(Spacer(1, 3))
            
            # ডাটা টেবিল তৈরি - কলামের প্রস্থ বড় করা হয়েছে
            data = [
                ["Student ID:", sid, "Full Name:", s[1]],
                ["Class:", s[2], "Father's Name:", s[4] or ""],
                ["Mother's Name:", s[5] or "", "Mobile No:", s[6] or ""],
                ["Emergency Contact:", emergency_contact, "Blood Group:", blood_group],
                ["Address:", s[7] or "", "Join Date:", s[8] or ""],
            ]
            
            # টেবিল পুরো পৃষ্ঠার প্রস্থে ছড়িয়ে দেওয়া হয়েছে
            page_width = (A4[0] - 0.8*inch)  # 0.4+0.4 inch margin
            col1_width = page_width * 0.18  # 18% (labels)
            col2_width = page_width * 0.32  # 32% (values)
            col3_width = page_width * 0.18  # 18% (labels)
            col4_width = page_width * 0.32  # 32% (values)
            
            table = Table(data, colWidths=[col1_width, col2_width, col3_width, col4_width])
            table.setStyle(TableStyle([
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#F3F4F6")),
                ('WORDWRAP', (1, 3), (1, 3), True),  # Emergency Contact এর জন্য
                ('WORDWRAP', (3, 3), (3, 3), True),  # Blood Group এর জন্য
            ]))
            elements.append(table)
            elements.append(Spacer(1, 8))
            
            # Signature
            sig_data = [
                ["_________________________", "_________________________"],
                ["Guardian Signature", "Authorized Signature"]
            ]
            sig_table = Table(sig_data, colWidths=[page_width/2, page_width/2])
            sig_table.setStyle(TableStyle([
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 1), (-1, -1), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
            ]))
            elements.append(sig_table)
            elements.append(Spacer(1, 2))
            
            from datetime import datetime
            elements.append(Paragraph(f"Date: {datetime.now().strftime('%d-%m-%Y')}", normal_style))
            
            # ========== Cut Line ==========
            elements.append(Spacer(1, 10))
            elements.append(Paragraph("-" * 90, small_style))
            elements.append(Paragraph("- - - - - - - - - - - CUT HERE - - - - - - - - - - -", small_style))
            elements.append(Paragraph("-" * 90, small_style))
            elements.append(Spacer(1, 6))
            
            # ========== Student Copy ==========
            elements.append(Paragraph("STUDENT COPY", subtitle_style))
            elements.append(Spacer(1, 2))
            
            # স্কুলের তথ্য
            elements.append(Paragraph(n.upper(), title_style))
            elements.append(Paragraph(f"{ad} | {co}", subtitle_style))
            elements.append(Spacer(1, 3))
            
            elements.append(Paragraph("STUDENT ADMISSION FORM", heading_style))
            elements.append(Spacer(1, 3))
            
            # ডাটা টেবিল (আবার)
            elements.append(table)
            elements.append(Spacer(1, 8))
            
            # Terms and Conditions (শুধু স্টুডেন্ট কপিতে)
            elements.append(Paragraph("Terms and Conditions:", styles['Heading5']))
            terms = """
            <para>
            1. This admission is subject to the rules and regulations of the institution.<br/>
            2. Fees must be paid within the 10th of every month.<br/>
            3. 75% attendance is mandatory for appearing in examinations.<br/>
            4. Any damage to institutional property will be compensated by the guardian.
            </para>
            """
            elements.append(Paragraph(terms, normal_style))
            elements.append(Spacer(1, 8))
            
            # Signature (আবার)
            elements.append(sig_table)
            elements.append(Spacer(1, 2))
            elements.append(Paragraph(f"Date: {datetime.now().strftime('%d-%m-%Y')}", normal_style))
            
            # ফুটার
            elements.append(Spacer(1, 3))
            elements.append(Paragraph("This copy is for the student. Please keep it for future reference.", small_style))
            
            # ✅ ওয়াটারমার্ক সহ PDF build
            doc.build(elements, onFirstPage=self.add_watermark_to_pdf, onLaterPages=self.add_watermark_to_pdf)
            
            # ফাইল ওপেন করার চেষ্টা
            if os.path.exists(file_path):
                try:
                    os.startfile(file_path)
                except:
                    messagebox.showinfo("Success", f"✅ Admission form saved at:\n{file_path}")
            
            messagebox.showinfo("Success", f"✅ Admission form generated successfully!")
                
        except Exception as e:
            messagebox.showerror("Error", f"😓 Oops! Couldn't print the document. Please try again: {str(e)}")
            
    # --- ফিন্যান্স ও লেজার (পাই চার্টসহ) ---
    def show_finance(self):
        """Display finance and ledger with categorized expenses"""
        self.clear_container()
        
        # Dark mode color palette
        CARD_BG = ("#FFFFFF", "#161B22")
        BORDER_COLOR = ("#D1D5DB", "#F3F4F6")
        TEXT_COLOR = ("#1E40AF", "#58A6FF")
        
        # Main frame
        self.upper_finance = ctk.CTkFrame(self.container, fg_color="transparent")
        self.upper_finance.pack(fill="both", expand=True)
        
        # Header frame
        header = ctk.CTkFrame(self.upper_finance, fg_color="transparent")
        header.pack(fill="x", pady=(0, 10))
        
        # Title
        title_label = ctk.CTkLabel(
            header, 
            text="💰 Finance & Ledger", 
            font=("Inter", 28, "bold"), 
            text_color=TEXT_COLOR
        )
        title_label.pack(side="left", padx=(0, 20))
        
        # Button frame
        button_frame = ctk.CTkFrame(header, fg_color="transparent")
        button_frame.pack(side="right")
        
        # Print Ledger button
        ctk.CTkButton(
            button_frame, 
            text="Print Ledger", 
            fg_color="#10B981", 
            hover_color="#059669", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.print_ledger_report
        ).pack(side="right", padx=5)
        
        # Delete Record button
        ctk.CTkButton(
            button_frame, 
            text="Delete Record", 
            fg_color="#EF4444", 
            hover_color="#B91C1C", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.delete_finance_record
        ).pack(side="right", padx=5)
        
        # Add Expense button (with dropdown)
        self.add_expense_btn = ctk.CTkButton(
            button_frame, 
            text="+ Expense ▼", 
            fg_color="#F59E0B", 
            hover_color="#D97706", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.show_expense_menu
        )
        self.add_expense_btn.pack(side="right", padx=5)
        
        # Add Fee button
        ctk.CTkButton(
            button_frame, 
            text="+ Fee", 
            fg_color="#3B82F6", 
            hover_color="#2563EB", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.add_finance_popup
        ).pack(side="right", padx=5)
        
        # Stats cards
        stats_frame = ctk.CTkFrame(self.upper_finance, fg_color="transparent")
        stats_frame.pack(fill="x", pady=(0, 15))
        
        # Get summary data
        conn = sqlite3.connect(DB_PATH, timeout=5)
        cur = conn.cursor()
        total_income = cur.execute("SELECT SUM(amount) FROM finance").fetchone()[0] or 0
        salary_exp = cur.execute("SELECT SUM(amount) FROM salary_payments").fetchone()[0] or 0
        other_exp = cur.execute("SELECT SUM(amount) FROM other_expenses").fetchone()[0] or 0
        total_expense = salary_exp + other_exp
        balance = total_income - total_expense
        
        # Get category-wise totals
        cur.execute("""
            SELECT category, SUM(amount) 
            FROM other_expenses 
            GROUP BY category
        """)
        category_expenses = dict(cur.fetchall())
        
        conn.close()
        
        # Create stat cards
        def create_stat_card(parent, title, amount, color, icon):
            card = ctk.CTkFrame(parent, fg_color=CARD_BG, corner_radius=12, width=220, height=90)
            card.pack(side="left", padx=(0, 12))
            card.pack_propagate(False)
            
            top_frame = ctk.CTkFrame(card, fg_color="transparent")
            top_frame.pack(fill="x", padx=12, pady=(12, 5))
            
            ctk.CTkLabel(top_frame, text=icon, font=("Inter", 20), text_color=color).pack(side="left")
            ctk.CTkLabel(top_frame, text=title, font=("Inter", 12), text_color=("gray20", "gray70")).pack(side="left", padx=(5, 0))
            
            ctk.CTkLabel(
                card, 
                text=f"৳ {amount:,.2f}", 
                font=("Inter", 20, "bold"), 
                text_color=color
            ).pack(anchor="w", padx=12)
            
            return card
        
        create_stat_card(stats_frame, "Total Balance", balance, "#3B82F6", "💵")
        create_stat_card(stats_frame, "Total Income", total_income, "#10B981", "📈")
        create_stat_card(stats_frame, "Total Expense", total_expense, "#EF4444", "📉")
        
        # Category Summary Cards
        category_frame = ctk.CTkFrame(self.upper_finance, fg_color="transparent")
        category_frame.pack(fill="x", pady=(0, 15))
        
        ctk.CTkLabel(
            category_frame,
            text="📊 Expense Categories",
            font=("Inter", 16, "bold"),
            text_color=("gray20", "gray70")
        ).pack(anchor="w", pady=(0, 10))
        
        # Get all categories
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cur = conn.cursor()
            cur.execute("SELECT name, description, color, icon FROM expense_categories WHERE is_active=1")
            categories = cur.fetchall()
            conn.close()
        except:
            categories = [
                ('Salary', 'Staff salaries', '#10B981', '👥'),
                ('Stationary', 'Books & supplies', '#F59E0B', '📚'),
                ('Electricity', 'Bills', '#EF4444', '⚡'),
                ('Rent', 'Office rent', '#8B5CF6', '🏢'),
                ('Maintenance', 'Repairs', '#EC4899', '🔧'),
                ('Marketing', 'Advertising', '#14B8A6', '📢'),
                ('Miscellaneous', 'Other expenses', '#6B7280', '📦'),
                ('Fee', 'Student fees', '#3B82F6', '💰'),
                ('Transport', 'Vehicle expenses', '#F97316', '🚌'),
                ('Food', 'Canteen expenses', '#84CC16', '🍲')
            ]
        
        # Create category cards in a grid - 5 per row
        cat_grid = ctk.CTkFrame(category_frame, fg_color="transparent")
        cat_grid.pack(fill="x")
        
        # Configure grid for 5 columns
        for i in range(5):
            cat_grid.columnconfigure(i, weight=1, uniform="column")
        
        for i, (cat_name, cat_desc, cat_color, cat_icon) in enumerate(categories[:10]):  # Limit to 10 categories
            # Get total for this category
            cat_total = category_expenses.get(cat_name, 0)
            
            # Calculate row and column (5 per row)
            row = i // 5
            col = i % 5
            
            # Create card - slightly smaller width for 5 per row
            card = ctk.CTkFrame(
                cat_grid, 
                fg_color=CARD_BG, 
                corner_radius=10,
                border_width=2,  # Thicker border
                border_color=cat_color,  # Use category color for border
                height=80
            )
            card.grid(row=row, column=col, padx=4, pady=4, sticky="ew")
            card.grid_propagate(False)
            
            # Make card clickable
            def make_cat_callback(cat_name):
                return lambda e=None: self.show_category_details(cat_name)
            
            callback = make_cat_callback(cat_name)
            card.bind("<Button-1>", callback)
            
            # Left side - Icon and name
            left_frame = ctk.CTkFrame(card, fg_color="transparent", width=120)
            left_frame.place(x=5, y=10)
            left_frame.bind("<Button-1>", callback)
            
            # Icon with background
            icon_bg = ctk.CTkFrame(left_frame, fg_color=cat_color, width=30, height=30, corner_radius=6)
            icon_bg.pack(side="left", padx=(0, 8))
            icon_bg.pack_propagate(False)
            icon_bg.bind("<Button-1>", callback)
            
            icon_label = ctk.CTkLabel(
                icon_bg,
                text=cat_icon,
                font=("Inter", 16),
                text_color="white"
            )
            icon_label.pack(expand=True)
            icon_label.bind("<Button-1>", callback)
            
            # Name and amount
            text_frame = ctk.CTkFrame(left_frame, fg_color="transparent")
            text_frame.pack(side="left")
            text_frame.bind("<Button-1>", callback)
            
            name_label = ctk.CTkLabel(
                text_frame,
                text=cat_name,
                font=("Inter", 12, "bold"),
                text_color=("gray20", "gray70")
            )
            name_label.pack(anchor="w")
            name_label.bind("<Button-1>", callback)
            
            total_label = ctk.CTkLabel(
                text_frame,
                text=f"৳ {cat_total:,.0f}",
                font=("Inter", 14, "bold"),
                text_color=cat_color
            )
            total_label.pack(anchor="w")
            total_label.bind("<Button-1>", callback)
            
            # Right side - Enhanced arrow button
            arrow_frame = ctk.CTkFrame(
                card, 
                fg_color=cat_color, 
                width=30, 
                height=30, 
                corner_radius=15  # Circular
            )
            arrow_frame.place(x=160, y=25)
            arrow_frame.bind("<Button-1>", callback)
            
            arrow_label = ctk.CTkLabel(
                arrow_frame,
                text="▶",
                font=("Inter", 14, "bold"),
                text_color="white"
            )
            arrow_label.pack(expand=True)
            arrow_label.bind("<Button-1>", callback)
            
            # Hover effect
            def on_enter(e, frame=card, color=cat_color):
                frame.configure(border_width=3, border_color=color)
            
            def on_leave(e, frame=card):
                frame.configure(border_width=2, border_color=frame.cget("fg_color"))
            
            card.bind("<Enter>", on_enter)
            card.bind("<Leave>", on_leave)
        
        # Main ledger table container
        self.ledger_container = ctk.CTkFrame(
            self.upper_finance, 
            fg_color=CARD_BG, 
            border_color=BORDER_COLOR, 
            border_width=2, 
            corner_radius=15
        )
        self.ledger_container.pack(fill="both", expand=True, padx=2, pady=5)
        
        # Create table with updated columns
        self.create_finance_treeview(self.ledger_container)
        self.refresh_finance_table()
        
        # Chart frame
        self.chart_frame = ctk.CTkFrame(
            self.container, 
            fg_color=CARD_BG, 
            border_color=BORDER_COLOR, 
            border_width=2, 
            height=300, 
            corner_radius=15
        )
        self.chart_frame.pack(fill="x", pady=15)
        self.chart_frame.pack_propagate(False)
        
        # Refresh chart
        self.after(100, self.update_finance_chart)
        
    def create_finance_treeview(self, parent):
        """Create finance treeview with expandable categories"""
        
        style = ttk.Style()
        style.theme_use("clam")
        
        current_mode = ctk.get_appearance_mode()
        
        if current_mode == "Dark":
            style.configure("Finance.Treeview", 
                            background="#161B22", 
                            foreground="#E6EDF3", 
                            fieldbackground="#161B22", 
                            rowheight=35,
                            borderwidth=0,
                            font=("Inter", 11))
            style.configure("Finance.Treeview.Heading", 
                            background="#0D1117", 
                            foreground="#58A6FF", 
                            font=("Inter", 11, "bold"),
                            borderwidth=1,
                            relief="flat")
            style.map("Finance.Treeview", 
                    background=[('selected', '#21262D')], 
                    foreground=[('selected', '#58A6FF')])
            
            style.configure("Category.Treeview", 
                            background="#1E293B", 
                            foreground="#58A6FF", 
                            fieldbackground="#1E293B", 
                            rowheight=35,
                            font=("Inter", 11, "bold"))
        else:
            style.configure("Finance.Treeview", 
                            background="white", 
                            foreground="black", 
                            fieldbackground="white", 
                            rowheight=35,
                            font=("Inter", 11))
            style.configure("Finance.Treeview.Heading", 
                            background="#F3F4F6", 
                            foreground="#1E40AF", 
                            font=("Inter", 11, "bold"))
            style.map("Finance.Treeview", 
                    background=[('selected', '#E5E7EB')], 
                    foreground=[('selected', '#1E40AF')])
            
            style.configure("Category.Treeview", 
                            background="#EFF6FF", 
                            foreground="#1E40AF", 
                            fieldbackground="#EFF6FF", 
                            rowheight=35,
                            font=("Inter", 11, "bold"))
        
        # Create treeview with extra columns for category expansion
        columns = ("Type", "Category", "Description", "Ref/Name", "Amount", "Date", "Status")
        self.finance_tree = ttk.Treeview(
            parent, 
            columns=columns, 
            show="tree headings", 
            height=12, 
            style="Finance.Treeview"
        )
        
        # Configure columns
        col_widths = [80, 100, 200, 150, 100, 100, 80]
        for col, width in zip(columns, col_widths):
            self.finance_tree.heading(col, text=col.upper())
            self.finance_tree.column(col, anchor="center", width=width)
        
        # Tree column for expand/collapse
        self.finance_tree.column("#0", width=30, minwidth=30)
        
        # Scrollbar
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=self.finance_tree.yview)
        self.finance_tree.configure(yscrollcommand=scrollbar.set)
        
        # Grid layout
        self.finance_tree.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        scrollbar.grid(row=0, column=1, sticky="ns", pady=5)
        
        parent.grid_rowconfigure(0, weight=1)
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_columnconfigure(1, weight=0)
        
        # Bind double-click to expand/collapse
        self.finance_tree.bind('<Double-1>', self.toggle_category_expand)
        
    def calendar_add_expense_popup(self):
        """ড্রপডাউন ক্যালেন্ডার সহ Expense যোগ করার পপআপ"""
        
        popup = ctk.CTkToplevel(self)
        popup.title("Add New Expense")
        popup.geometry("500x650")  # সাইজ বাড়ানো হয়েছে
        popup.configure(fg_color=self.BG_DARK)
        popup.attributes('-topmost', True)
        popup.attributes('-topmost', False)
        popup.grab_set()
        popup.resizable(False, False)
        
        # মেইন ফ্রেম - expand=True দিয়ে
        main_frame = ctk.CTkFrame(popup, fg_color=self.CARD_DARK, corner_radius=15)
        main_frame.pack(expand=True, fill="both", padx=15, pady=15)
        
        # ========== কন্টেন্ট ফ্রেম (যাতে সব কন্টেন্ট থাকে) ==========
        content_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        content_frame.pack(expand=True, fill="both", padx=10, pady=10)
        
        # Expense Title
        ctk.CTkLabel(content_frame, text="Expense Title:", anchor="w", font=("Inter", 13, "bold"), text_color=self.TEXT_PRIMARY).pack(fill="x", pady=(5, 2))
        title_entry = ctk.CTkEntry(content_frame, height=38, font=("Inter", 13), placeholder_text="e.g., Electricity Bill")
        title_entry.pack(fill="x", pady=(0, 12))
        
        # Amount
        ctk.CTkLabel(content_frame, text="Amount (৳):", anchor="w", font=("Inter", 13, "bold"), text_color=self.TEXT_PRIMARY).pack(fill="x", pady=(0, 2))
        amount_entry = ctk.CTkEntry(content_frame, height=38, font=("Inter", 13), placeholder_text="0.00")
        amount_entry.pack(fill="x", pady=(0, 12))
        
        # Date Section
        ctk.CTkLabel(content_frame, text="Select Date:", anchor="w", font=("Inter", 13, "bold"), text_color=self.TEXT_PRIMARY).pack(fill="x", pady=(0, 2))
        
        from datetime import datetime
        today = datetime.now()
        current_date = today.strftime("%d-%m-%Y")
        
        selected_date_label = ctk.CTkLabel(
            content_frame,
            text=f"📅 {current_date}",
            font=("Inter", 14, "bold"),
            text_color="#58A6FF",
            anchor="w"
        )
        selected_date_label.pack(fill="x", pady=(0, 8))
        
        # ক্যালেন্ডার ফ্রেম
        calendar_frame = ctk.CTkFrame(content_frame, fg_color="#1E293B", corner_radius=10, height=200)
        calendar_frame.pack(fill="x", pady=(0, 12))
        calendar_frame.pack_propagate(False)
        
        # ক্যালেন্ডার হেডার
        cal_header = ctk.CTkFrame(calendar_frame, fg_color="transparent", height=35)
        cal_header.pack(fill="x", padx=8, pady=(5, 0))
        cal_header.pack_propagate(False)
        
        # মাস সিলেক্ট ফ্রেম
        month_frame = ctk.CTkFrame(cal_header, fg_color="transparent")
        month_frame.pack(side="left")
        
        months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        month_var = ctk.StringVar(value=months[today.month-1])
        month_dropdown = ctk.CTkComboBox(
            month_frame,
            values=months,
            variable=month_var,
            width=80,
            height=28,
            font=("Inter", 12),
            dropdown_font=("Inter", 12),
            state="readonly"
        )
        month_dropdown.pack(side="left")
        
        # বছর সিলেক্ট ফ্রেম
        year_frame = ctk.CTkFrame(cal_header, fg_color="transparent")
        year_frame.pack(side="left", padx=(5, 0))
        
        current_year = today.year
        years = [str(year) for year in range(current_year-5, current_year+6)]
        year_var = ctk.StringVar(value=str(current_year))
        year_dropdown = ctk.CTkComboBox(
            year_frame,
            values=years,
            variable=year_var,
            width=80,
            height=28,
            font=("Inter", 12),
            dropdown_font=("Inter", 12),
            state="readonly"
        )
        year_dropdown.pack(side="left")
        
        # Today বাটন
        today_btn = ctk.CTkButton(
            cal_header,
            text="Today",
            width=60,
            height=28,
            fg_color="#3B82F6",
            hover_color="#2563EB",
            font=("Inter", 11, "bold"),
            corner_radius=5
        )
        today_btn.pack(side="right")
        
        # ক্যালেন্ডার গ্রিড
        days_frame = ctk.CTkFrame(calendar_frame, fg_color="transparent")
        days_frame.pack(padx=8, pady=5, fill="both", expand=True)
        
        week_days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        for i, day in enumerate(week_days):
            ctk.CTkLabel(
                days_frame,
                text=day,
                font=("Inter", 10, "bold"),
                text_color="#8B949E",
                width=38
            ).grid(row=0, column=i, padx=1, pady=1)
        
        date_buttons = []
        
        def update_calendar(*args):
            month_name = month_var.get()
            year_str = year_var.get()
            
            if not month_name or not year_str:
                return
                
            try:
                for btn in date_buttons:
                    btn.destroy()
                date_buttons.clear()
                
                month = months.index(month_name) + 1
                year = int(year_str)
                
                from calendar import monthrange
                first_day, num_days = monthrange(year, month)
                
                start_col = first_day
                row = 1
                col = start_col
                
                for day in range(1, num_days + 1):
                    btn = ctk.CTkButton(
                        days_frame,
                        text=str(day),
                        width=34,
                        height=26,
                        fg_color="#2D3748",
                        hover_color="#3B82F6",
                        font=("Inter", 10),
                        corner_radius=4
                    )
                    btn.grid(row=row, column=col, padx=1, pady=1)
                    
                    def make_selector(d=day, m=month, y=year):
                        def select():
                            selected = f"{d:02d}-{m:02d}-{y}"
                            selected_date_label.configure(text=f"📅 {selected}")
                        return select
                    
                    btn.configure(command=make_selector(day, month, year))
                    date_buttons.append(btn)
                    
                    col += 1
                    if col > 6:
                        col = 0
                        row += 1
            except Exception as e:
                print(f"Calendar update error: {e}")
        
        def go_today():
            month_var.set(months[today.month-1])
            year_var.set(str(today.year))
            selected_date_label.configure(text=f"📅 {current_date}")
            popup.after(100, update_calendar)
        
        today_btn.configure(command=go_today)
        
        popup.after(100, update_calendar)
        month_var.trace_add("write", update_calendar)
        year_var.trace_add("write", update_calendar)
        
        # Description
        ctk.CTkLabel(content_frame, text="Description (Optional):", anchor="w", font=("Inter", 13, "bold"), text_color=self.TEXT_PRIMARY).pack(fill="x", pady=(10, 2))
        desc_entry = ctk.CTkTextbox(content_frame, height=60, font=("Inter", 12))
        desc_entry.pack(fill="x", pady=(0, 15))
        
        # ========== বাটন ফ্রেম (সবসময় নিচে থাকবে) ==========
        button_frame = ctk.CTkFrame(content_frame, fg_color="transparent")
        button_frame.pack(fill="x", pady=(5, 5))
        
        def save_expense():
            title = title_entry.get().strip()
            amount = amount_entry.get().strip()
            date_text = selected_date_label.cget("text").replace("📅 ", "")
            description = desc_entry.get("1.0", "end-1c").strip()
            
            if not title or not amount:
                messagebox.showerror("Error", "Please fill all required fields!")
                return
            
            try:
                amount = float(amount)
            except ValueError:
                messagebox.showerror("Error", "Please enter a valid amount!")
                return
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                cursor.execute("""
                    INSERT INTO other_expenses (title, amount, date)
                    VALUES (?, ?, ?)
                """, (title, amount, date_text))
                
                conn.commit()
                conn.close()
                
                messagebox.showinfo("Success", "Expense added successfully!")
                popup.destroy()
                
                self.refresh_finance_table()
                self.update_finance_chart()
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save expense: {str(e)}")
        
        # Save বাটন
        save_btn = ctk.CTkButton(
            button_frame,
            text="💾 Save Expense",
            command=save_expense,
            height=40,
            fg_color="#10B981",
            hover_color="#059669",
            font=("Inter", 13, "bold")
        )
        save_btn.pack(side="left", fill="x", expand=True, padx=(0, 5))
        
        # Cancel বাটন
        cancel_btn = ctk.CTkButton(
            button_frame,
            text="✖ Cancel",
            command=popup.destroy,
            height=40,
            fg_color="#6B7280",
            hover_color="#4B5563",
            font=("Inter", 13, "bold")
        )
        cancel_btn.pack(side="right", fill="x", expand=True, padx=(5, 0))

    def create_treeview_in_frame(self, frame, cols):
        """আপডেটেড Treeview - ডার্ক মোড সাপোর্ট সহ"""
        # স্টাইল কনফিগারেশন
        style = ttk.Style()
        style.theme_use("clam")  # 'clam' থিম বেশি কাস্টমাইজযোগ্য
        
        current_mode = ctk.get_appearance_mode()
        
        # ডার্ক মোডের জন্য টেবিল স্টাইল
        if current_mode == "Dark":
            style.configure("Custom.Treeview", 
                            background="#161B22", 
                            foreground="#E6EDF3", 
                            fieldbackground="#161B22", 
                            rowheight=35,
                            borderwidth=0,
                            font=("Inter", 11))
            style.configure("Custom.Treeview.Heading", 
                            background="#0D1117", 
                            foreground="#58A6FF", 
                            font=("Inter", 11, "bold"),
                            borderwidth=1,
                            relief="flat")
            style.map("Custom.Treeview", 
                    background=[('selected', '#21262D')], 
                    foreground=[('selected', '#58A6FF')])
            
            # স্ক্রলবার স্টাইল (ডার্ক মোডের জন্য)
            if ctk.get_appearance_mode() == "Dark":
                style.configure("Vertical.TScrollbar", 
                                background="#0D1117", 
                                troughcolor="#161B22", 
                                arrowcolor="#58A6FF",
                                bordercolor="#161B22",
                                relief="flat")
            else:
                style.configure("Custom.Treeview", 
                                background="white", 
                                foreground="black", 
                                fieldbackground="white", 
                                rowheight=35,
                                font=("Inter", 11))
                style.configure("Custom.Treeview.Heading", 
                                background="#F3F4F6", 
                                foreground="#1E40AF", 
                                font=("Inter", 11, "bold"))
                style.map("Custom.Treeview", 
                        background=[('selected', '#E5E7EB')], 
                        foreground=[('selected', '#1E40AF')])

        # টেবিল তৈরি (Custom.Treeview স্টাইল ব্যবহার করে)
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", height=12, style="Custom.Treeview")
        
        for c in cols: 
            self.tree.heading(c, text=c.upper())
            
            # কলামের প্রস্থ সেট করা
            if c == "ID": width = 60
            elif c == "Type": width = 80
            elif c == "Ref/Name": width = 150
            elif c == "Description": width = 200
            elif c == "Amount": width = 100
            elif c == "Date": width = 100
            else: width = 120
            
            self.tree.column(c, anchor="center", width=width)
        
        # স্ক্রলবার
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview, style="Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        # প্যাক করার পরিবর্তে গ্রিড ব্যবহার করা হয়েছে যাতে স্ক্রলবার ঠিকঠাক বসে
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(5, 0), pady=5)
        scrollbar.grid(row=0, column=1, sticky="ns", pady=5)
        
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_columnconfigure(1, weight=0)

    def update_finance_chart(self):
        # চার্ট ফ্রেমের পুরনো জিনিস মুছে ফেলা
        for widget in self.chart_frame.winfo_children(): widget.destroy()
        
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5); cur = conn.cursor()
            inc = cur.execute("SELECT SUM(amount) FROM finance").fetchone()[0] or 0
            exp_s = cur.execute("SELECT SUM(amount) FROM salary_payments").fetchone()[0] or 0
            exp_o = cur.execute("SELECT SUM(amount) FROM other_expenses").fetchone()[0] or 0
            conn.close()
            
            total_exp = exp_s + exp_o
            
            # মোড অনুযায়ী কালার সেট
            mode = ctk.get_appearance_mode()
            bg_color = "#161B22" if mode == "Dark" else "white"
            text_color = "#E6EDF3" if mode == "Dark" else "black"

            if inc == 0 and total_exp == 0:
                ctk.CTkLabel(self.chart_frame, text="No financial data available", text_color=text_color).pack(pady=50)
                return

            # ম্যাটপ্লটলিব পাই চার্ট তৈরি (ব্যাকগ্রাউন্ড কালার ফিক্সড)
            fig, ax = plt.subplots(figsize=(5, 3), dpi=100, facecolor=bg_color)
            ax.set_facecolor(bg_color)
            
            labels = ['Income', 'Expenses']
            sizes = [inc, total_exp]
            colors = ['#10B981', '#EF4444']
            
            # চার্টের টেক্সট কালার ডাইনামিক করা হয়েছে
            wedges, texts, autotexts = ax.pie(sizes, labels=labels, autopct='%1.1f%%', 
                                              startangle=90, colors=colors, 
                                              textprops={'color': text_color, 'fontsize': 9})
            
            # পারসেন্টেজ টেক্সট সাদা রাখা হয়েছে যাতে সব মোডেই পড়া যায়
            for autotext in autotexts:
                autotext.set_color('white')
                autotext.set_weight('bold')

            ax.axis('equal') 
            plt.title("Income vs Expense Ratio", fontsize=11, fontweight='bold', color=text_color)

            # টি কে ইন্টার ক্যানভাসে চার্টটি বসানো
            canvas = FigureCanvasTkAgg(fig, master=self.chart_frame)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="both", expand=True)
            plt.close(fig) 
            
        except Exception as e:
            print(f"Chart Error: {e}")

    # রিফ্রেশ ফাংশন আপডেট (যাতে চার্টও রিফ্রেশ হয়)
    def refresh_finance_table(self):
        """Refresh finance table with categorized view"""
        
        # Clear existing items
        for item in self.finance_tree.get_children():
            self.finance_tree.delete(item)
        
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            
            # Get all expense categories
            cursor.execute("SELECT name, icon, color FROM expense_categories WHERE is_active=1")
            categories = cursor.fetchall()
            
            # Get income (fees)
            cursor.execute("""
                SELECT f.id, 'INCOME', 'Fee', f.type, s.name, f.amount, f.date, 'Paid'
                FROM finance f 
                JOIN students s ON f.student_id = s.id
                ORDER BY f.date DESC
            """)
            income_data = cursor.fetchall()
            
            # Get salary expenses
            cursor.execute("""
                SELECT sp.id, 'EXPENSE', 'Salary', sp.month, st.name, sp.amount, sp.date, 'Paid'
                FROM salary_payments sp 
                JOIN staff st ON sp.staff_id = st.id
                ORDER BY sp.date DESC
            """)
            salary_data = cursor.fetchall()
            
            # Get other expenses by category
            cursor.execute("""
                SELECT id, 'EXPENSE', COALESCE(category, 'General'), title, '', amount, date, 'Paid'
                FROM other_expenses
                ORDER BY date DESC
            """)
            other_data = cursor.fetchall()
            
            conn.close()
            
            # Add income category (always on top)
            income_total = 0
            for row in income_data:
                try:
                    income_total += float(row[5]) if row[5] else 0
                except:
                    pass
            
            income_item = self.finance_tree.insert("", "end", text="▶", 
                                                values=("INCOME", "Fee Collections", f"Total: ৳ {income_total:,.0f}", "", "", "", ""),
                                                tags=('category', 'income'))
            self.finance_tree.item(income_item, open=False)
            
            # Add income details (initially hidden)
            for data in income_data[:10]:  # Show last 10
                self.finance_tree.insert(income_item, "end", values=data[1:], tags=('detail',))
            
            # Add expense categories
            for cat_name, cat_icon, cat_color in categories:
                # Calculate category total
                cat_total = 0
                cat_items = []
                
                # Check in salary (if category is Salary)
                if cat_name == "Salary":
                    for data in salary_data:
                        try:
                            amt = float(data[5]) if data[5] else 0
                            cat_total += amt
                            cat_items.append(data)
                        except:
                            pass
                
                # Check in other expenses
                for data in other_data:
                    if data[2] == cat_name:
                        try:
                            amt = float(data[5]) if data[5] else 0
                            cat_total += amt
                            cat_items.append(data)
                        except:
                            pass
                
                if cat_total > 0 or cat_items:
                    # Create category item
                    cat_item = self.finance_tree.insert("", "end", text="▶",
                                                    values=("EXPENSE", cat_name, f"{cat_icon} Total: ৳ {cat_total:,.0f}", "", "", "", ""),
                                                    tags=('category', cat_name))
                    self.finance_tree.item(cat_item, open=False)
                    
                    # Add details (initially hidden)
                    for data in cat_items[:10]:  # Show last 10
                        self.finance_tree.insert(cat_item, "end", values=data[1:], tags=('detail',))
            
            # Configure tags
            self.finance_tree.tag_configure('category', font=('Inter', 11, 'bold'))
            self.finance_tree.tag_configure('income', foreground='#10B981')
            self.finance_tree.tag_configure('detail', font=('Inter', 10))
            
            # Update chart
            if hasattr(self, 'chart_frame') and self.chart_frame.winfo_exists():
                self.update_finance_chart()
                
        except Exception as e:
            print(f"Error refreshing finance table: {e}")
            
    def toggle_category_expand(self, event):
        """Expand or collapse category in treeview"""
        item = self.finance_tree.identify_row(event.y)
        if not item:
            return
        
        # Check if it's a category item
        tags = self.finance_tree.item(item, "tags")
        if "category" in tags:
            # Toggle expand/collapse
            children = self.finance_tree.get_children(item)
            if children:
                # Collapse - hide children
                for child in children:
                    self.finance_tree.detach(child)
            else:
                # Expand - show children
                category = self.finance_tree.item(item, "values")[1]
                # Instead of load_category_details, we just expand
                # The details are already loaded in refresh_finance_table
                pass
                
    def show_category_details(self, category):
        """Show detailed view of a specific category"""
        
        # Create popup window
        popup = ctk.CTkToplevel(self)
        popup.title(f"{category} Details")
        popup.geometry("900x600")
        popup.attributes("-topmost", True)
        
        # Center window
        popup.update_idletasks()
        x = (popup.winfo_screenwidth() // 2) - (900 // 2)
        y = (popup.winfo_screenheight() // 2) - (600 // 2)
        popup.geometry(f"+{x}+{y}")
        
        # Header with category color
        header_colors = {
            'Salary': '#10B981',
            'Fee': '#3B82F6',
            'Stationary': '#F59E0B',
            'Electricity': '#EF4444',
            'Rent': '#8B5CF6',
            'Maintenance': '#EC4899',
            'Marketing': '#14B8A6',
            'Miscellaneous': '#6B7280'
        }
        header_color = header_colors.get(category, '#3B82F6')
        
        header = ctk.CTkFrame(popup, fg_color=header_color, height=60, corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)
        
        # Header content
        header_content = ctk.CTkFrame(header, fg_color="transparent")
        header_content.pack(expand=True, fill="both", padx=20)
        
        ctk.CTkLabel(
            header_content,
            text=f"{category} - Detailed Report",
            font=("Inter", 20, "bold"),
            text_color="white"
        ).pack(side="left", pady=15)
        
        # Close button in header
        close_btn = ctk.CTkButton(
            header_content,
            text="✖",
            width=30,
            height=30,
            fg_color="white",
            text_color=header_color,
            hover_color="#EEF2F6",
            font=("Inter", 16, "bold"),
            command=popup.destroy
        )
        close_btn.pack(side="right", pady=15)
        
        # Main frame
        main_frame = ctk.CTkFrame(popup, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=20, pady=15)
        
        # Filter frame
        filter_frame = ctk.CTkFrame(main_frame, fg_color=("#F3F4F6", "#1E293B"), corner_radius=10)
        filter_frame.pack(fill="x", pady=(0, 15))
        
        filter_content = ctk.CTkFrame(filter_frame, fg_color="transparent")
        filter_content.pack(padx=15, pady=12)
        
        ctk.CTkLabel(
            filter_content,
            text="📅 Date Range:",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).pack(side="left", padx=(0, 10))
        
        from tkcalendar import DateEntry
        from datetime import datetime, timedelta
        
        date_frame = ctk.CTkFrame(filter_content, fg_color="transparent")
        date_frame.pack(side="left")
        
        from_date = DateEntry(
            date_frame,
            width=12,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd'
        )
        from_date.pack(side="left", padx=2)
        
        ctk.CTkLabel(date_frame, text="to", font=("Inter", 12)).pack(side="left", padx=5)
        
        to_date = DateEntry(
            date_frame,
            width=12,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd'
        )
        to_date.pack(side="left", padx=2)
        
        # Set default dates
        from_date.set_date((datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d"))
        to_date.set_date(datetime.now().strftime("%Y-%m-%d"))
        
        # Export buttons
        btn_frame = ctk.CTkFrame(filter_content, fg_color="transparent")
        btn_frame.pack(side="right")
        
        ctk.CTkButton(
            btn_frame,
            text="🔍 Apply Filter",
            command=lambda: load_category_data(),
            fg_color=header_color,
            hover_color=header_color,
            width=100,
            height=32
        ).pack(side="left", padx=2)
        
        ctk.CTkButton(
            btn_frame,
            text="📥 Export PDF",
            command=lambda: export_category_pdf(category, from_date.get(), to_date.get()),
            fg_color="#10B981",
            hover_color="#059669",
            width=100,
            height=32
        ).pack(side="left", padx=2)
        
        # Summary cards
        summary_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        summary_frame.pack(fill="x", pady=(0, 15))
        
        total_card = ctk.CTkFrame(summary_frame, fg_color=("#FFFFFF", "#161B22"), corner_radius=10, height=70)
        total_card.pack(side="left", padx=(0, 10), fill="x", expand=True)
        total_card.pack_propagate(False)
        
        ctk.CTkLabel(
            total_card,
            text="Total Amount",
            font=("Inter", 11),
            text_color=("gray40", "gray60")
        ).pack(pady=(12, 2))
        
        total_amount_label = ctk.CTkLabel(
            total_card,
            text="৳ 0.00",
            font=("Inter", 18, "bold"),
            text_color=header_color
        )
        total_amount_label.pack()
        
        count_card = ctk.CTkFrame(summary_frame, fg_color=("#FFFFFF", "#161B22"), corner_radius=10, height=70)
        count_card.pack(side="left", fill="x", expand=True)
        count_card.pack_propagate(False)
        
        ctk.CTkLabel(
            count_card,
            text="Number of Entries",
            font=("Inter", 11),
            text_color=("gray40", "gray60")
        ).pack(pady=(12, 2))
        
        count_label = ctk.CTkLabel(
            count_card,
            text="0",
            font=("Inter", 18, "bold"),
            text_color=header_color
        )
        count_label.pack()
        
        # Table container
        table_container = ctk.CTkFrame(main_frame, fg_color=("#FFFFFF", "#161B22"), corner_radius=10)
        table_container.pack(fill="both", expand=True)
        
        # Create treeview
        from tkinter import ttk
        
        style = ttk.Style()
        style.theme_use("clam")
        
        if ctk.get_appearance_mode() == "Dark":
            style.configure("Category.Treeview",
                        background="#161B22",
                        foreground="#E6EDF3",
                        fieldbackground="#161B22",
                        rowheight=35,
                        font=("Inter", 11))
            style.configure("Category.Treeview.Heading",
                        background="#0D1117",
                        foreground="#58A6FF",
                        font=("Inter", 11, "bold"))
        else:
            style.configure("Category.Treeview",
                        background="white",
                        foreground="black",
                        fieldbackground="white",
                        rowheight=35,
                        font=("Inter", 11))
            style.configure("Category.Treeview.Heading",
                        background="#F3F4F6",
                        foreground="#1E40AF",
                        font=("Inter", 11, "bold"))
        
        # Define columns based on category
        if category == "Salary":
            columns = ("Date", "Staff Name", "Month", "Amount", "Status")
            col_widths = [100, 200, 150, 100, 80]
        else:
            columns = ("Date", "Description", "Reference", "Amount", "Status")
            col_widths = [100, 250, 200, 100, 80]
        
        tree = ttk.Treeview(
            table_container,
            columns=columns,
            show="headings",
            style="Category.Treeview",
            height=15
        )
        
        for col, width in zip(columns, col_widths):
            tree.heading(col, text=col)
            tree.column(col, anchor="center", width=width)
        
        # Scrollbars
        vsb = ttk.Scrollbar(table_container, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(table_container, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        
        # Grid layout
        tree.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        vsb.grid(row=0, column=1, sticky="ns", pady=10)
        hsb.grid(row=1, column=0, sticky="ew", padx=10)
        
        table_container.grid_rowconfigure(0, weight=1)
        table_container.grid_columnconfigure(0, weight=1)
        
        def load_category_data():
            """Load data for this category"""
            # Clear existing
            for item in tree.get_children():
                tree.delete(item)
            
            from_d = from_date.get()
            to_d = to_date.get()
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                total = 0
                count = 0
                
                if category == "Salary":
                    cursor.execute("""
                        SELECT sp.date, st.name, sp.month, sp.amount, 'Paid'
                        FROM salary_payments sp
                        JOIN staff st ON sp.staff_id = st.id
                        WHERE sp.date BETWEEN ? AND ?
                        ORDER BY sp.date DESC
                    """, (from_d, to_d))
                    
                    for row in cursor.fetchall():
                        # Convert amount to float safely
                        try:
                            amount = float(row[3]) if row[3] else 0
                        except (ValueError, TypeError):
                            amount = 0
                        
                        tree.insert("", "end", values=(
                            row[0], 
                            row[1], 
                            row[2], 
                            f"৳ {amount:,.2f}", 
                            row[4]
                        ))
                        total += amount
                        count += 1
                
                else:
                    cursor.execute("""
                        SELECT date, title, 'Expense', amount, 'Paid'
                        FROM other_expenses
                        WHERE category = ? AND date BETWEEN ? AND ?
                        ORDER BY date DESC
                    """, (category, from_d, to_d))
                    
                    for row in cursor.fetchall():
                        # Convert amount to float safely
                        try:
                            amount = float(row[3]) if row[3] else 0
                        except (ValueError, TypeError):
                            amount = 0
                        
                        tree.insert("", "end", values=(
                            row[0], 
                            row[1], 
                            row[2], 
                            f"৳ {amount:,.2f}", 
                            row[4]
                        ))
                        total += amount
                        count += 1
                
                conn.close()
                
                # Update summary labels
                total_amount_label.configure(text=f"৳ {total:,.2f}")
                count_label.configure(text=str(count))
                
            except Exception as e:
                print(f"Error loading category data: {e}")
                messagebox.showerror("Error", f"Failed to load data: {str(e)}")
        
        def export_category_pdf(cat, from_d, to_d):
            """Export category data to PDF"""
            try:
                from fpdf import FPDF
                from datetime import datetime
                
                pdf = FPDF()
                pdf.add_page()
                
                # Header
                pdf.set_font("Arial", 'B', 16)
                pdf.cell(190, 10, f"{cat} Report", 0, 1, 'C')
                pdf.set_font("Arial", '', 10)
                pdf.cell(190, 5, f"Period: {from_d} to {to_d}", 0, 1, 'C')
                pdf.cell(190, 5, f"Generated: {datetime.now().strftime('%d-%m-%Y %H:%M')}", 0, 1, 'C')
                pdf.ln(10)
                
                # Table header
                pdf.set_font("Arial", 'B', 10)
                for col in columns:
                    pdf.cell(col_widths[columns.index(col)] * 0.8, 8, col, 1, 0, 'C')
                pdf.ln()
                
                # Table data
                pdf.set_font("Arial", '', 9)
                total_sum = 0
                
                for item in tree.get_children():
                    values = tree.item(item, "values")
                    for i, val in enumerate(values):
                        # Remove ৳ symbol for PDF
                        if i == 3 and isinstance(val, str) and '৳' in val:
                            val = val.replace('৳', 'BDT')
                        pdf.cell(col_widths[i] * 0.8, 7, str(val)[:20], 1, 0, 'C')
                        
                        # Calculate total
                        if i == 3:
                            try:
                                amt_str = val.replace('৳', '').replace(',', '').strip()
                                total_sum += float(amt_str)
                            except:
                                pass
                    
                    pdf.ln()
                
                # Total
                pdf.ln(5)
                pdf.set_font("Arial", 'B', 11)
                pdf.cell(130, 8, "Total:", 0, 0, 'R')
                pdf.cell(60, 8, f"BDT {total_sum:,.2f}", 0, 1, 'R')
                
                # Save file
                reports_dir = get_reports_dir()
                filename = os.path.join(reports_dir, f"{cat}_Report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf")
                pdf.output(filename)
                
                if os.path.exists(filename):
                    os.startfile(filename)
                    messagebox.showinfo("Success", f"PDF saved: {filename}")
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to export PDF: {str(e)}")
        
        # Load initial data
        load_category_data()
        
    def show_expense_menu(self):
        """Show expense category menu"""
        
        # Create popup menu
        menu = tk.Menu(self, tearoff=0, bg="#2D3748", fg="#E6EDF3", 
                    activebackground="#58A6FF", activeforeground="white",
                    font=("Inter", 11))
        
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            cursor.execute("SELECT name, icon FROM expense_categories WHERE is_active=1")
            categories = cursor.fetchall()
            conn.close()
            
            # Fix lambda function to capture cat_name correctly
            def make_menu_command(cat_name, cat_icon):
                if cat_name == "Salary":
                    return lambda: self.add_salary_popup()
                else:
                    return lambda: self.add_category_expense_popup(cat_name)
            
            for cat_name, cat_icon in categories:
                menu.add_command(
                    label=f"{cat_icon} {cat_name}",
                    command=make_menu_command(cat_name, cat_icon)
                )
            
            menu.add_separator()
            menu.add_command(label="📦 Other", command=self.add_other_expense_popup)
            
        except Exception as e:
            print(f"Error loading categories: {e}")
            # Fallback menu
            menu.add_command(label="👥 Salary", command=self.add_salary_popup)
            menu.add_command(label="📚 Stationary", command=lambda: self.add_category_expense_popup("Stationary"))
            menu.add_command(label="⚡ Electricity", command=lambda: self.add_category_expense_popup("Electricity"))
            menu.add_command(label="🏢 Rent", command=lambda: self.add_category_expense_popup("Rent"))
            menu.add_command(label="📦 Miscellaneous", command=self.add_other_expense_popup)
        
        # Show menu at button position
        try:
            x = self.add_expense_btn.winfo_rootx()
            y = self.add_expense_btn.winfo_rooty() + self.add_expense_btn.winfo_height()
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def add_category_expense_popup(self, category):
        """Add expense for specific category"""
        from datetime import date
        
        popup = ctk.CTkToplevel(self)
        popup.title(f"Add {category} Expense")
        popup.geometry("400x350")
        popup.attributes("-topmost", True)
        
        ctk.CTkLabel(popup, text=f"📝 {category} Expense", font=("Inter", 18, "bold")).pack(pady=20)
        
        title = ctk.CTkEntry(popup, placeholder_text="Description", width=300)
        title.pack(pady=10)
        
        amount = ctk.CTkEntry(popup, placeholder_text="Amount", width=300)
        amount.pack(pady=10)
        
        def save():
            t = title.get()
            a = amount.get()
            
            if not t or not a:
                messagebox.showwarning("Warning", "Please fill all fields!")
                return
            
            try:
                a_float = float(a)
            except:
                messagebox.showwarning("Warning", "Please enter valid amount!")
                return
            
            conn = sqlite3.connect(DB_PATH, timeout=5)
            conn.execute(
                "INSERT INTO other_expenses (title, amount, date, category) VALUES (?,?,?,?)",
                (t, a_float, date.today().strftime("%Y-%m-%d"), category)
            )
            conn.commit()
            conn.close()
            
            popup.destroy()
            self.show_finance()
            messagebox.showinfo("Success", f"{category} expense added successfully!")
        
        ctk.CTkButton(popup, text="Save", command=save, fg_color="#10B981").pack(pady=20)

    def delete_finance_record(self):
        """Delete selected finance record"""
        if self.user_role == "Operator":
            messagebox.showwarning("Permission Denied", "❌ Delete restricted: This is an operator account.")
            return
        
        sel = self.finance_tree.selection()
        if not sel:
            messagebox.showwarning("Warning", "Please select a record to delete!")
            return
        
        # Check if it's a category (can't delete category)
        tags = self.finance_tree.item(sel[0], "tags")
        if "category" in tags:
            messagebox.showwarning("Warning", "Cannot delete category! Select a detail item.")
            return
        
        data = self.finance_tree.item(sel[0])['values']
        if not data or len(data) < 2:
            return
        
        rid = data[0]  # ID
        rtype = data[1]  # Type (INCOME/EXPENSE)
        rcategory = data[2]  # Category
        
        if messagebox.askyesno("Confirm", "Are you sure to delete this record?"):
            conn = sqlite3.connect(DB_PATH, timeout=5)
            if rtype == 'INCOME':
                conn.execute("DELETE FROM finance WHERE id=?", (rid,))
            elif rcategory == 'Salary':
                conn.execute("DELETE FROM salary_payments WHERE id=?", (rid,))
            else:
                conn.execute("DELETE FROM other_expenses WHERE id=?", (rid,))
            conn.commit()
            conn.close()
            self.refresh_finance_table()
            messagebox.showinfo("Success", "Record deleted successfully!")

    def print_ledger_report(self):
        """Print ledger report with categorized data"""
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cur = conn.cursor()
            
            # Calculate totals
            inc = float(cur.execute("SELECT SUM(amount) FROM finance").fetchone()[0] or 0)
            exp_s = float(cur.execute("SELECT SUM(amount) FROM salary_payments").fetchone()[0] or 0)
            exp_o = float(cur.execute("SELECT SUM(amount) FROM other_expenses").fetchone()[0] or 0)
            total_exp = exp_s + exp_o
            net_balance = inc - total_exp
            
            # Get category-wise expenses
            cur.execute("""
                SELECT COALESCE(category, 'General'), SUM(amount) 
                FROM other_expenses 
                GROUP BY COALESCE(category, 'General')
            """)
            category_expenses = cur.fetchall()
            
            school = cur.execute("SELECT name, address, contact FROM school_info WHERE id=1").fetchone()
            conn.close()

            # Create PDF
            from fpdf import FPDF
            from datetime import datetime
            
            # Custom PDF class to handle encoding
            class PDF(FPDF):
                def header(self):
                    # Skip header for now
                    pass
                
                def footer(self):
                    # Skip footer for now
                    pass
            
            pdf = PDF()
            pdf.add_page()
            
            # Set font that supports basic characters
            pdf.set_font("Arial", '', 10)
            
            # Header
            pdf.set_font("Arial", 'B', 20)
            school_name = school[0] if school and school[0] else "Zayaanify ERP"
            # Remove any special characters
            school_name = school_name.encode('ascii', 'ignore').decode('ascii')
            pdf.cell(190, 10, school_name.upper(), 0, 1, 'C')
            
            pdf.set_font("Arial", '', 10)
            address = school[1] if school and school[1] else "Dhaka"
            contact = school[2] if school and school[2] else "01XXXXXXXXX"
            address = address.encode('ascii', 'ignore').decode('ascii')
            contact = contact.encode('ascii', 'ignore').decode('ascii')
            pdf.cell(190, 5, f"{address} | {contact}", 0, 1, 'C')
            pdf.ln(5)
            
            # Report title
            pdf.set_font("Arial", 'B', 16)
            pdf.cell(190, 10, "GENERAL LEDGER REPORT", 0, 1, 'C')
            pdf.set_font("Arial", '', 10)
            pdf.cell(190, 5, f"Generated on: {datetime.now().strftime('%d-%m-%Y %H:%M')}", 0, 1, 'C')
            pdf.ln(10)
            
            # Summary section
            pdf.set_font("Arial", 'B', 12)
            pdf.set_fill_color(230, 230, 230)
            pdf.cell(190, 8, "FINANCIAL SUMMARY", 1, 1, 'C', True)
            pdf.ln(2)
            
            pdf.set_font("Arial", '', 11)
            pdf.cell(100, 8, f"Total Income:", 0, 0)
            pdf.cell(90, 8, f"BDT {inc:,.2f}", 0, 1, 'R')  # BDT instead of ৳
            
            pdf.cell(100, 8, f"Total Expense:", 0, 0)
            pdf.cell(90, 8, f"BDT {total_exp:,.2f}", 0, 1, 'R')  # BDT instead of ৳
            
            pdf.set_font("Arial", 'B', 12)
            pdf.set_fill_color(240, 240, 240)
            pdf.cell(100, 10, f"Net Balance:", 0, 0)
            
            # Color code net balance
            if net_balance >= 0:
                pdf.set_text_color(0, 128, 0)  # Green for profit
            else:
                pdf.set_text_color(255, 0, 0)  # Red for loss
                
            pdf.cell(90, 10, f"BDT {net_balance:,.2f}", 0, 1, 'R', True)  # BDT instead of ৳
            pdf.set_text_color(0, 0, 0)  # Reset to black
            pdf.ln(10)
            
            # Category-wise breakdown
            if category_expenses:
                pdf.set_font("Arial", 'B', 12)
                pdf.set_fill_color(230, 230, 230)
                pdf.cell(190, 8, "EXPENSE BY CATEGORY", 1, 1, 'C', True)
                pdf.ln(2)
                
                pdf.set_font("Arial", 'B', 10)
                pdf.cell(100, 8, "Category", 1, 0, 'C')
                pdf.cell(90, 8, "Amount (BDT)", 1, 1, 'C')  # BDT instead of ৳
                
                pdf.set_font("Arial", '', 10)
                for cat, amt in category_expenses:
                    cat_str = str(cat).encode('ascii', 'ignore').decode('ascii')
                    pdf.cell(100, 7, cat_str, 1, 0)
                    pdf.cell(90, 7, f"{float(amt):,.2f}", 1, 1, 'R')
                
                pdf.ln(5)
            
            # Recent transactions (last 10)
            pdf.set_font("Arial", 'B', 12)
            pdf.set_fill_color(230, 230, 230)
            pdf.cell(190, 8, "RECENT TRANSACTIONS", 1, 1, 'C', True)
            pdf.ln(2)
            
            # Get recent transactions
            transactions = []
            
            try:
                conn2 = sqlite3.connect(DB_PATH, timeout=5)
                cur2 = conn2.cursor()
                
                # Get recent income
                cur2.execute("""
                    SELECT 'INCOME' as type, 'Fee' as category, f.type as description, 
                        s.name as ref, f.amount, f.date
                    FROM finance f
                    JOIN students s ON f.student_id = s.id
                    ORDER BY f.date DESC LIMIT 10
                """)
                income_trans = cur2.fetchall()
                transactions.extend(income_trans)
                
                # Get recent expenses
                cur2.execute("""
                    SELECT 'EXPENSE' as type, COALESCE(category, 'General') as category, 
                        title as description, '' as ref, amount, date
                    FROM other_expenses
                    ORDER BY date DESC LIMIT 10
                """)
                expense_trans = cur2.fetchall()
                transactions.extend(expense_trans)
                
                conn2.close()
            except:
                pass
            
            if transactions:
                # Sort by date (newest first)
                transactions.sort(key=lambda x: x[5] if len(x) > 5 else '', reverse=True)
                
                # Table headers
                pdf.set_font("Arial", 'B', 9)
                pdf.cell(20, 8, "Type", 1, 0, 'C')
                pdf.cell(30, 8, "Category", 1, 0, 'C')
                pdf.cell(55, 8, "Description", 1, 0, 'C')
                pdf.cell(30, 8, "Reference", 1, 0, 'C')
                pdf.cell(25, 8, "Amount", 1, 0, 'C')
                pdf.cell(30, 8, "Date", 1, 1, 'C')
                
                # Table data
                pdf.set_font("Arial", '', 8)
                for trans in transactions[:15]:  # Show last 15
                    if len(trans) >= 6:
                        t_type = str(trans[0])[:10]
                        t_cat = str(trans[1]).encode('ascii', 'ignore').decode('ascii')[:15]
                        t_desc = str(trans[2]).encode('ascii', 'ignore').decode('ascii')[:20]
                        t_ref = str(trans[3]).encode('ascii', 'ignore').decode('ascii')[:15] if trans[3] else ""
                        
                        try:
                            t_amt = float(trans[4])
                            t_amt_str = f"{t_amt:,.0f}"
                        except:
                            t_amt_str = str(trans[4])[:10]
                        
                        t_date = str(trans[5])[:10]
                        
                        pdf.cell(20, 6, t_type, 1, 0, 'C')
                        pdf.cell(30, 6, t_cat, 1, 0, 'C')
                        pdf.cell(55, 6, t_desc, 1, 0, 'L')
                        pdf.cell(30, 6, t_ref, 1, 0, 'C')
                        pdf.cell(25, 6, t_amt_str, 1, 0, 'R')
                        pdf.cell(30, 6, t_date, 1, 1, 'C')
            else:
                pdf.cell(190, 8, "No recent transactions found", 1, 1, 'C')
            
            pdf.ln(10)
            
            # Footer
            pdf.set_font("Arial", 'I', 8)
            pdf.cell(190, 5, f"Report Generated by Zayaanify ERP", 0, 1, 'C')
            pdf.cell(190, 5, f"Page {pdf.page_no()}", 0, 1, 'C')

            # Save file
            reports_dir = get_reports_dir()
            filename = os.path.join(reports_dir, f"Ledger_Report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf")
            pdf.output(filename, 'F')
            
            # Open the file
            if os.path.exists(filename):
                os.startfile(filename)
                messagebox.showinfo("Success", f"✅ Ledger report saved as:\n{filename}")
            
        except Exception as e: 
            import traceback
            print(traceback.format_exc())
            messagebox.showerror("Error", f"⚠️ Financial data could not be processed: {str(e)}")

    def add_finance_popup(self):
        """Add fee payment popup with multiple month selection - মাসের তথ্য সঠিকভাবে সংরক্ষণ সহ"""
        pop = ctk.CTkToplevel(self)
        pop.geometry("560600")
        pop.title("Add Fee Payment")
        pop.attributes("-topmost", True)
        pop.resizable(False, False)
        
        # Center window
        pop.update_idletasks()
        x = (pop.winfo_screenwidth() // 2) - (560 // 2)
        y = (pop.winfo_screenheight() // 2) - (600 // 2)
        pop.geometry(f"+{x}+{y}")
        
        # Header
        header_frame = ctk.CTkFrame(pop, fg_color="#3B82F6", height=40, corner_radius=0)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)
        
        ctk.CTkLabel(
            header_frame,
            text="💰 Add Fee Payment",
            font=("Inter", 16, "bold"),
            text_color="white"
        ).pack(pady=8)
        
        # মেইন ফ্রেম
        main_frame = ctk.CTkFrame(pop, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=20, pady=15)
        
        # Student ID
        ctk.CTkLabel(
            main_frame,
            text="Student ID:",
            font=("Inter", 11, "bold"),
            text_color=("gray20", "gray70"),
            anchor="w"
        ).pack(anchor="w", pady=(0, 2))
        
        sid_entry = ctk.CTkEntry(
            main_frame,
            placeholder_text="Enter Student ID",
            height=34,
            font=("Inter", 11)
        )
        sid_entry.pack(fill="x", pady=(0, 8))
        
        # Student Name (auto-fetch)
        name_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        name_frame.pack(fill="x", pady=(0, 8))
        
        ctk.CTkLabel(
            name_frame,
            text="Student Name:",
            font=("Inter", 11, "bold"),
            text_color=("gray20", "gray70")
        ).pack(anchor="w")
        
        name_label = ctk.CTkLabel(
            name_frame,
            text="",
            font=("Inter", 11),
            text_color=("#3B82F6", "#60A5FA")
        )
        name_label.pack(anchor="w")
        
        # Fetch student info
        def fetch_student_info():
            s_id = sid_entry.get().strip()
            if not s_id:
                return
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                cursor.execute("SELECT name, class FROM students WHERE id=?", (s_id,))
                student = cursor.fetchone()
                conn.close()
                
                if student:
                    name_label.configure(text=f"{student[0]} (Class: {student[1]})")
                else:
                    name_label.configure(text="Student not found!", text_color="#EF4444")
            except:
                name_label.configure(text="Error fetching data", text_color="#EF4444")
        
        sid_entry.bind("<FocusOut>", lambda e: fetch_student_info())
        
        # মাস সিলেকশন
        ctk.CTkLabel(
            main_frame,
            text="Select Month(s):",
            font=("Inter", 11, "bold"),
            text_color=("gray20", "gray70"),
            anchor="w"
        ).pack(anchor="w", pady=(12, 2))
        
        months_frame = ctk.CTkFrame(main_frame, fg_color=("gray97", "#1E293B"), corner_radius=8)
        months_frame.pack(fill="x", pady=(0, 8))
        
        months = ["January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December"]
        
        month_vars = {}
        
        from datetime import datetime
        current_month = datetime.now().strftime("%B")
        
        # ৪ কলাম গ্রিড
        for i in range(4):
            months_frame.grid_columnconfigure(i, weight=1)
        
        for i, month in enumerate(months):
            row = i // 4
            col = i % 4
            
            var = ctk.BooleanVar(value=(month == current_month))
            month_vars[month] = var
            
            cb = ctk.CTkCheckBox(
                months_frame,
                text=month,
                variable=var,
                font=("Inter", 10),
                text_color=("gray20", "gray70"),
                checkmark_color="#3B82F6",
                border_color=("#9CA3AF", "#6B7280"),
                width=100,
                height=24
            )
            cb.grid(row=row, column=col, padx=4, pady=4, sticky="w")
        
        # Select All / Deselect All
        select_frame = ctk.CTkFrame(months_frame, fg_color="transparent")
        select_frame.grid(row=3, column=0, columnspan=4, pady=(6, 6))
        
        def select_all():
            for var in month_vars.values():
                var.set(True)
            update_selected_label()
        
        def deselect_all():
            for var in month_vars.values():
                var.set(False)
            update_selected_label()
        
        ctk.CTkButton(
            select_frame,
            text="Select All",
            command=select_all,
            width=80,
            height=26,
            fg_color="#3B82F6",
            hover_color="#2563EB",
            font=("Inter", 10)
        ).pack(side="left", padx=(0, 10))
        
        ctk.CTkButton(
            select_frame,
            text="Deselect All",
            command=deselect_all,
            width=90,
            height=26,
            fg_color="#6B7280",
            hover_color="#4B5563",
            font=("Inter", 10)
        ).pack(side="left")
        
        # Selected months label
        selected_label = ctk.CTkLabel(
            main_frame,
            text="",
            font=("Inter", 10),
            text_color="#10B981",
            anchor="w"
        )
        selected_label.pack(anchor="w", pady=(5, 8))
        
        def update_selected_label(*args):
            selected = [month for month, var in month_vars.items() if var.get()]
            if selected:
                display = ", ".join(selected)
                if len(display) > 60:
                    display = display[:57] + "..."
                selected_label.configure(text=f"📌 {display}")
            else:
                selected_label.configure(text="⚠️ No month selected!", text_color="#EF4444")
        
        # Amount
        ctk.CTkLabel(
            main_frame,
            text="Amount (৳):",
            font=("Inter", 11, "bold"),
            text_color=("gray20", "gray70"),
            anchor="w"
        ).pack(anchor="w", pady=(8, 2))
        
        amt_entry = ctk.CTkEntry(
            main_frame,
            placeholder_text="Enter amount",
            height=36,
            font=("Inter", 11)
        )
        amt_entry.pack(fill="x", pady=(0, 10))
        
        # Payment type
        ctk.CTkLabel(
            main_frame,
            text="Payment Type:",
            font=("Inter", 11, "bold"),
            text_color=("gray20", "gray70"),
            anchor="w"
        ).pack(anchor="w", pady=(5, 2))
        
        type_combo = ctk.CTkComboBox(
            main_frame,
            values=["Monthly Fee", "Admission Fee", "Exam Fee", "Others"],
            height=34,
            font=("Inter", 11),
            fg_color=("white", "#2D2D2D")
        )
        type_combo.pack(fill="x", pady=(0, 15))
        type_combo.set("Monthly Fee")
        
        def save():
            s_id = sid_entry.get().strip()
            s_amt = amt_entry.get().strip()
            p_type = type_combo.get()
            
            selected_months = [month for month, var in month_vars.items() if var.get()]
            if not selected_months:
                messagebox.showwarning("Warning", "❌ Please select at least one month!")
                return
            
            # ✅ মাসের নাম কমা দিয়ে জয়েন করা
            months_str = ", ".join(selected_months)
            #print(f"✅ Saving months: {months_str}")  # ডিবাগ করার জন্য

            if not s_id or not s_amt:
                messagebox.showwarning("Warning", "❌ Please fill in all fields!")
                return
            
            try:
                s_amt_float = float(s_amt)
                if s_amt_float <= 0:
                    messagebox.showwarning("Warning", "❌ Amount must be greater than zero!")
                    return
            except ValueError:
                messagebox.showwarning("Warning", "❌ Please enter a valid amount!")
                return
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM students WHERE id=?", (s_id,))
                student = cursor.fetchone()
                
                if not student:
                    conn.close()
                    messagebox.showerror("Error", f"Student ID {s_id} not found!")
                    return
                
                student_name = student[0]
                today_date = date.today().strftime("%Y-%m-%d")
                
                # ✅ months_str সঠিকভাবে সেভ করা হচ্ছে
                cursor.execute(
                    "INSERT INTO finance (student_id, amount, date, type, category, months) VALUES (?,?,?,?,?,?)",
                    (s_id, s_amt_float, today_date, p_type, "Fee", months_str)
                )
                conn.commit()
                conn.close()
                
                pop.destroy()
                self.show_finance()
                
                month_display = months_str
                if messagebox.askyesno("Print Receipt", f"Do you want to print receipt for {student_name}?\n\n📌 Month(s): {month_display}\n💰 Amount: ৳ {s_amt_float:,.2f}"):
                    self.print_fee_receipt(s_id, s_amt_float, today_date, months_str)  # ✅ months_str পাঠানো হচ্ছে
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save: {str(e)}")
        
        # বাটন ফ্রেম
        button_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        button_frame.pack(fill="x", pady=(10, 5))
        
        ctk.CTkButton(
            button_frame,
            text="💾 Save Payment",
            command=save,
            fg_color="#10B981",
            hover_color="#059669",
            height=40,
            font=("Inter", 13, "bold")
        ).pack(side="left", padx=(0, 10), fill="x", expand=True)
        
        ctk.CTkButton(
            button_frame,
            text="✖ Cancel",
            command=pop.destroy,
            fg_color="#EF4444",
            hover_color="#DC2626",
            height=40,
            font=("Inter", 13, "bold")
        ).pack(side="right", fill="x", expand=True)
        
        # ইনিশিয়াল আপডেট
        update_selected_label()
        
        for var in month_vars.values():
            var.trace_add('write', lambda *args: update_selected_label())
        
        pop.grab_set()

    def print_fee_receipt(self, student_id, amount, date, months_str=None):
        """স্টুডেন্টের ফি রসিদ প্রিন্ট করুন - charmap এরর ফিক্সড"""
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib import colors
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.units import inch
            from datetime import datetime
        except ImportError:
            messagebox.showerror("Library Missing", "Please install reportlab first!\nRun: pip install reportlab")
            return
        
        import os
        import sqlite3
        
        # ✅ মাসের তথ্য নির্ধারণ
        final_months = ""
        
        if months_str and months_str.strip() and months_str != "None":
            final_months = months_str
        
        if not final_months:
            try:
                conn_check = sqlite3.connect(DB_PATH, timeout=5)
                cursor_check = conn_check.cursor()
                cursor_check.execute(
                    "SELECT months FROM finance WHERE student_id=? AND date=? ORDER BY id DESC LIMIT 1", 
                    (student_id, date)
                )
                result = cursor_check.fetchone()
                conn_check.close()
                if result and result[0] and result[0].strip() and result[0] != "None":
                    final_months = result[0]
            except:
                pass
        
        if not final_months:
            try:
                payment_date = datetime.strptime(date, "%Y-%m-%d")
                final_months = payment_date.strftime("%B %Y")
            except:
                final_months = "Monthly Fee"
        
        if not final_months or final_months == "None":
            final_months = "Monthly Fee"
        
        try:
            # তথ্য সংগ্রহ - সব স্ট্রিংকে ascii তে কনভার্ট করা হচ্ছে charmap এরর এড়ানোর জন্য
            conn = sqlite3.connect(DB_PATH, timeout=5)
            
            branding = conn.execute("SELECT name, address, contact FROM school_info WHERE id=1").fetchone()
            
            # ✅ গুরুত্বপূর্ণ: সব স্ট্রিংকে ascii তে কনভার্ট করুন (বাংলা বাদ দেওয়ার জন্য)
            school_name = branding[0] if branding else "Zayaanify Coaching"
            # শুধুমাত্র ইংরেজি অক্ষর, সংখ্যা এবং সাধারণ চিহ্ন রাখুন
            school_name = ''.join(c for c in school_name if ord(c) < 128 or c == ' ')
            school_name = school_name.strip() if school_name.strip() else "Zayaanify Coaching"
            
            school_address = branding[1] if branding else "Dhaka, Bangladesh"
            school_address = ''.join(c for c in school_address if ord(c) < 128 or c == ' ')
            school_address = school_address.strip() if school_address.strip() else "Dhaka, Bangladesh"
            
            school_contact = branding[2] if branding else "01XXXXXXXXX"
            school_contact = ''.join(c for c in school_contact if ord(c) < 128 or c == ' ')
            school_contact = school_contact.strip() if school_contact.strip() else "01XXXXXXXXX"
            
            student = conn.execute("SELECT name, class FROM students WHERE id=?", (student_id,)).fetchone()
            conn.close()
            
            if not student:
                messagebox.showerror("Error", "Student not found!")
                return
            
            student_name = student[0] if student[0] else "Unknown"
            student_name = ''.join(c for c in student_name if ord(c) < 128 or c == ' ')
            student_name = student_name.strip() if student_name.strip() else "Unknown"
            
            student_class = student[1] if student[1] else "N/A"
            student_class = ''.join(c for c in student_class if ord(c) < 128 or c == ' ')
            student_class = student_class.strip() if student_class.strip() else "N/A"
            
            # মাসের তথ্যও পরিষ্কার করুন
            final_months = ''.join(c for c in final_months if ord(c) < 128 or c == ' ' or c == ',' or c == '-')
            final_months = final_months.strip() if final_months.strip() else "Monthly Fee"
            
            # Reports ফোল্ডার তৈরি
            reports_dir = get_reports_dir()
            
            # রসিদ নম্বর
            receipt_counter_file = os.path.join(reports_dir, "receipt_counter.txt")
            if os.path.exists(receipt_counter_file):
                with open(receipt_counter_file, 'r') as f:
                    next_receipt_no = int(f.read().strip()) + 1
            else:
                next_receipt_no = 1001
            
            receipt_no = f"RCP-{next_receipt_no}"
            
            with open(receipt_counter_file, 'w') as f:
                f.write(str(next_receipt_no))
            
            filename = os.path.join(reports_dir, f"Fee_Receipt_{student_id}_{date.replace('-', '_')}_{receipt_no}.pdf")
            
            # PDF ডকুমেন্ট
            doc = SimpleDocTemplate(
                filename, 
                pagesize=A4,
                leftMargin=0.7*inch,
                rightMargin=0.7*inch,
                topMargin=0.5*inch,
                bottomMargin=0.5*inch
            )
            elements = []
            styles = getSampleStyleSheet()
            
            # স্টাইল - সব ইংরেজিতে
            header_style = ParagraphStyle('HeaderStyle', parent=styles['Heading1'], fontSize=18, textColor=colors.black, alignment=1, spaceAfter=2, fontName='Helvetica-Bold')
            address_style = ParagraphStyle('AddressStyle', parent=styles['Normal'], fontSize=9, textColor=colors.gray, alignment=1, spaceAfter=10)
            title_style = ParagraphStyle('TitleStyle', parent=styles['Heading2'], fontSize=14, textColor=colors.black, alignment=1, spaceAfter=12, fontName='Helvetica-Bold')
            label_style = ParagraphStyle('LabelStyle', parent=styles['Normal'], fontSize=9, textColor=colors.darkgray, alignment=2, fontName='Helvetica')
            value_style = ParagraphStyle('ValueStyle', parent=styles['Normal'], fontSize=10, textColor=colors.black, alignment=0, fontName='Helvetica')
            copy_style = ParagraphStyle('CopyStyle', parent=styles['Normal'], fontSize=10, textColor=colors.darkgray, alignment=1, fontName='Helvetica-Bold')
            footer_style = ParagraphStyle('FooterStyle', parent=styles['Normal'], fontSize=8, textColor=colors.lightgrey, alignment=1, spaceAfter=5)
            
            # STUDENT COPY
            elements.append(Paragraph(school_name.upper(), header_style))
            elements.append(Paragraph(f"{school_address}    {school_contact}", address_style))
            
            line_style = ParagraphStyle('LineStyle', parent=styles['Normal'], fontSize=1, textColor=colors.lightgrey)
            elements.append(Paragraph("_" * 100, line_style))
            elements.append(Spacer(1, 8))
            
            elements.append(Paragraph("- STUDENT COPY -", copy_style))
            elements.append(Spacer(1, 5))
            elements.append(Paragraph("MONEY RECEIPT", title_style))
            
            date_str = datetime.now().strftime('%d-%m-%Y')
            
            info_data = [
                [Paragraph("Receipt No.:", label_style), Paragraph(receipt_no, value_style),
                Paragraph("Date:", label_style), Paragraph(date_str, value_style)]
            ]
            info_table = Table(info_data, colWidths=[70, 130, 50, 150])
            info_table.setStyle(TableStyle([
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 0),
                ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ]))
            elements.append(info_table)
            elements.append(Spacer(1, 10))
            
            # ✅ মাসের তথ্য সহ টেবিল
            data = [
                ["Student ID:", student_id, "Student Name:", student_name],
                ["Class:", student_class, "Payment Type:", "Monthly Fee"],
                ["Month(s):", final_months, "Amount (TK):", f"{amount:,.2f}"],
            ]
            
            table = Table(data, colWidths=[70, 130, 70, 130])
            table.setStyle(TableStyle([
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (-1, -1), 10),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('ALIGN', (0, 0), (0, -1), 'LEFT'),
                ('ALIGN', (1, 0), (1, -1), 'LEFT'),
                ('ALIGN', (2, 0), (2, -1), 'LEFT'),
                ('ALIGN', (3, 0), (3, -1), 'LEFT'),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.lightgrey),
                # Month(s) row - হাইলাইট করা হবে কিন্তু SPAN নয়
                ('BACKGROUND', (0, 2), (-1, 2), colors.HexColor("#EFF6FF")),
                ('TEXTCOLOR', (0, 2), (0, 2), colors.HexColor("#1E40AF")),
                ('FONTNAME', (0, 2), (0, 2), 'Helvetica-Bold'),
                # Month নামের সেলটি (col 1, row 2) বোল্ড ও নীল
                ('TEXTCOLOR', (1, 2), (1, 2), colors.HexColor("#1E40AF")),
                ('FONTNAME', (1, 2), (1, 2), 'Helvetica-Bold'),
                ('FONTSIZE', (1, 2), (1, 2), 10),
                # Amount সেল
                ('ALIGN', (3, 2), (3, 2), 'RIGHT'),
                ('FONTSIZE', (3, 2), (3, 2), 12),
                ('FONTNAME', (3, 2), (3, 2), 'Helvetica-Bold'),
            ]))
            elements.append(table)
            elements.append(Spacer(1, 15))
            
            # In Words - শুধু সংখ্যা
            def number_to_words(num):
                return f"{num} Taka Only"
            
            inwords_style = ParagraphStyle('InWordsStyle', parent=styles['Normal'], fontSize=10, textColor=colors.darkgray, alignment=0, fontName='Helvetica')
            elements.append(Paragraph(f"In Words: {number_to_words(amount)}", inwords_style))
            elements.append(Spacer(1, 25))
            
            # স্বাক্ষর
            sig_data = [
                ["", ""],
                ["_________________________", "_________________________"],
                ["Student/Guardian Signature", "Authorized Signature"]
            ]
            sig_table = Table(sig_data, colWidths=[200, 200])
            sig_table.setStyle(TableStyle([
                ('ALIGN', (0, 1), (-1, -1), 'CENTER'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('TEXTCOLOR', (0, 2), (-1, 2), colors.darkgray),
                ('LINEABOVE', (0, 1), (-1, 1), 1, colors.lightgrey),
            ]))
            elements.append(sig_table)
            
            # Cut Line
            elements.append(Spacer(1, 30))
            cut_style = ParagraphStyle('CutStyle', parent=styles['Normal'], fontSize=8, textColor=colors.lightgrey, alignment=1)
            elements.append(Paragraph("-" * 100, cut_style))
            elements.append(Paragraph("CUT HERE", cut_style))
            elements.append(Paragraph("-" * 100, cut_style))
            elements.append(Spacer(1, 15))
            
            # OFFICE COPY
            elements.append(Paragraph("- OFFICE COPY -", copy_style))
            elements.append(Spacer(1, 5))
            elements.append(Paragraph("MONEY RECEIPT", title_style))
            
            elements.append(info_table)
            elements.append(Spacer(1, 10))
            elements.append(table)
            elements.append(Spacer(1, 15))
            elements.append(Paragraph(f"In Words: {number_to_words(amount)}", inwords_style))
            elements.append(Spacer(1, 25))
            
            office_sig_data = [
                ["", ""],
                ["_________________________", "_________________________"],
                ["", "Authorized Signature"]
            ]
            office_sig_table = Table(office_sig_data, colWidths=[200, 200])
            office_sig_table.setStyle(TableStyle([
                ('ALIGN', (0, 1), (-1, -1), 'CENTER'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('LINEABOVE', (0, 1), (1, 1), 1, colors.lightgrey),
            ]))
            elements.append(office_sig_table)
            
            elements.append(Spacer(1, 15))
            elements.append(Paragraph("This is a computer generated document.", footer_style))
            elements.append(Paragraph(f"Generated by Zayaanify ERP - {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}", footer_style))
            
            # PDF build
            doc.build(elements, onFirstPage=self.add_watermark_to_pdf, onLaterPages=self.add_watermark_to_pdf)
            
            if os.path.exists(filename):
                os.startfile(filename)
            
            messagebox.showinfo("✅ Success", f"Fee receipt generated!\nReceipt No: {receipt_no}\nMonth(s): {final_months}")
            
        except Exception as e:
            import traceback
            error_details = traceback.format_exc()
            print(f"PDF Error: {error_details}")
            messagebox.showerror("Error", f"Failed to generate receipt: {str(e)}\n\nPlease make sure all data contains only English characters.")
            
    def print_salary_slip(self, staff_id, staff_name, amount, month):
        """স্যালারি স্লিপ প্রিন্ট করুন - ক্লিন ভার্সন"""
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib import colors
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.units import inch, cm
            from datetime import datetime
        except ImportError:
            messagebox.showerror("Library Missing", "Please install reportlab first!\nRun: pip install reportlab")
            return
        
        import os
        import sqlite3
        
        try:
            # ১. তথ্য সংগ্রহ
            conn = sqlite3.connect(DB_PATH, timeout=5)
            
            # স্কুলের তথ্য
            branding = conn.execute("SELECT name, address, contact FROM school_info WHERE id=1").fetchone()
            school_name = branding[0] if branding else "Zayaanify Coaching"
            school_address = branding[1] if branding else "Dhaka"
            school_contact = branding[2] if branding else "01XXXXXXXXX"
            
            # স্টাফ তথ্য
            staff = conn.execute("SELECT role FROM staff WHERE id=?", (staff_id,)).fetchone()
            staff_role = staff[0] if staff else "Staff"
            conn.close()
            
            # Reports ফোল্ডার তৈরি
            reports_dir = get_reports_dir()
            
            # ফাইল পাথ
            filename = os.path.join(reports_dir, f"Salary_Slip_{staff_id}_{month.replace(' ', '_')}.pdf")
            
            # PDF ডকুমেন্ট তৈরি
            doc = SimpleDocTemplate(
                filename, 
                pagesize=A4,
                leftMargin=1.5*cm,
                rightMargin=1.5*cm,
                topMargin=1*cm,
                bottomMargin=1*cm
            )
            elements = []
            styles = getSampleStyleSheet()
            
            # ========== ক্লিন স্টাইল ==========
            
            # হেডার স্টাইল (স্কুলের নাম) - কালার সরানো
            header_style = ParagraphStyle(
                'HeaderStyle',
                parent=styles['Heading1'],
                fontSize=20,
                textColor=colors.black,
                alignment=1,  # Center
                spaceAfter=2,
                fontName='Helvetica-Bold'
            )
            
            # সাবহেডার স্টাইল (ঠিকানা)
            address_style = ParagraphStyle(
                'AddressStyle',
                parent=styles['Normal'],
                fontSize=9,
                textColor=colors.gray,
                alignment=1,
                spaceAfter=10
            )
            
            # টাইটেল স্টাইল (SALARY SLIP) - ব্যাকগ্রাউন্ড সরানো
            title_style = ParagraphStyle(
                'TitleStyle',
                parent=styles['Heading2'],
                fontSize=16,
                textColor=colors.black,
                alignment=1,
                spaceAfter=12,
                fontName='Helvetica-Bold'
            )
            
            # লেবেল স্টাইল
            label_style = ParagraphStyle(
                'LabelStyle',
                parent=styles['Normal'],
                fontSize=9,
                textColor=colors.darkgray,
                alignment=2,  # Right
                fontName='Helvetica'
            )
            
            # ভ্যালু স্টাইল
            value_style = ParagraphStyle(
                'ValueStyle',
                parent=styles['Normal'],
                fontSize=10,
                textColor=colors.black,
                alignment=0,  # Left
                fontName='Helvetica'
            )
            
            # ফুটার স্টাইল
            footer_style = ParagraphStyle(
                'FooterStyle',
                parent=styles['Normal'],
                fontSize=8,
                textColor=colors.lightgrey,
                alignment=1,
                spaceAfter=5
            )
            
            # ========== STAFF COPY ==========
            elements.append(Paragraph(school_name.upper(), header_style))
            elements.append(Paragraph(f"{school_address}    {school_contact}", address_style))
            
            # সরল রেখা (আন্ডারস্কোরের পরিবর্তে)
            elements.append(Spacer(1, 5))
            line_style = ParagraphStyle('LineStyle', parent=styles['Normal'], fontSize=1, textColor=colors.lightgrey)
            elements.append(Paragraph("_" * 100, line_style))
            elements.append(Spacer(1, 10))
            
            # কপি টাইপ (STAFF COPY) - কালার সরানো
            copy_style = ParagraphStyle(
                'CopyStyle',
                parent=styles['Normal'],
                fontSize=10,
                textColor=colors.darkgray,
                alignment=1,
                fontName='Helvetica-Bold'
            )
            elements.append(Paragraph("- STAFF COPY -", copy_style))
            elements.append(Spacer(1, 5))
            
            elements.append(Paragraph("SALARY PAYMENT SLIP", title_style))
            
            # রসিদ নং এবং তারিখ
            receipt_no = f"SLP-{staff_id}-{datetime.now().strftime('%Y%m%d')}"
            date_str = datetime.now().strftime('%d-%m-%Y')
            
            info_data = [
                [Paragraph("Receipt No.:", label_style), Paragraph(receipt_no, value_style),
                 Paragraph("Date:", label_style), Paragraph(date_str, value_style)]
            ]
            info_table = Table(info_data, colWidths=[70, 140, 50, 140])
            info_table.setStyle(TableStyle([
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 0),
                ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ]))
            elements.append(info_table)
            elements.append(Spacer(1, 10))
            
            # ========== প্রধান তথ্য টেবিল ==========
            data = [
                ["Staff ID:", staff_id, "Staff Name:", staff_name],
                ["Month:", month, "Role:", staff_role],
                ["", "", "Amount (TK):", f"{amount}"],
            ]
            
            table = Table(data, colWidths=[70, 130, 70, 130])
            table.setStyle(TableStyle([
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (-1, -1), 10),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('ALIGN', (1, 0), (1, -1), 'LEFT'),
                ('ALIGN', (3, 0), (3, -1), 'LEFT'),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.lightgrey),
                ('SPAN', (0, 2), (1, 2)),  # Amount লেবেল স্প্যান
                ('ALIGN', (3, 2), (3, 2), 'RIGHT'),
                ('FONTSIZE', (3, 2), (3, 2), 12),
                ('FONTNAME', (3, 2), (3, 2), 'Helvetica-Bold'),
            ]))
            elements.append(table)
            elements.append(Spacer(1, 15))
            
            # In Words
            def number_to_words(num):
                return f"{num} Taka Only"
            
            inwords_style = ParagraphStyle(
                'InWordsStyle',
                parent=styles['Normal'],
                fontSize=10,
                textColor=colors.darkgray,
                alignment=0,
                fontName='Helvetica'
            )
            elements.append(Paragraph(f"In Words: {number_to_words(amount)}", inwords_style))
            elements.append(Spacer(1, 20))
            
            # ========== স্বাক্ষর বিভাগ ==========
            sig_data = [
                ["", ""],
                ["_________________________", "_________________________"],
                ["Recipient Signature", "Authorized Signature"]
            ]
            sig_table = Table(sig_data, colWidths=[200, 200])
            sig_table.setStyle(TableStyle([
                ('ALIGN', (0, 1), (-1, -1), 'CENTER'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('TEXTCOLOR', (0, 2), (-1, 2), colors.darkgray),
                ('LINEABOVE', (0, 1), (-1, 1), 1, colors.lightgrey),
            ]))
            elements.append(sig_table)
            
            # ========== Cut Line ==========
            elements.append(Spacer(1, 25))
            cut_style = ParagraphStyle('CutStyle', parent=styles['Normal'], fontSize=8, textColor=colors.lightgrey, alignment=1)
            elements.append(Paragraph("-" * 100, cut_style))
            elements.append(Paragraph("CUT HERE", cut_style))
            elements.append(Paragraph("-" * 100, cut_style))
            elements.append(Spacer(1, 15))
            
            # ========== OFFICE COPY ==========
            elements.append(Paragraph("- OFFICE COPY -", copy_style))
            elements.append(Spacer(1, 5))
            elements.append(Paragraph("SALARY PAYMENT SLIP", title_style))
            
            # আবার তথ্য (Office Copy)
            elements.append(info_table)
            elements.append(Spacer(1, 10))
            elements.append(table)
            elements.append(Spacer(1, 15))
            elements.append(Paragraph(f"In Words: {number_to_words(amount)}", inwords_style))
            elements.append(Spacer(1, 20))
            elements.append(sig_table)
            
            # ফুটার
            elements.append(Spacer(1, 15))
            elements.append(Paragraph("This is a computer generated document.", footer_style))
            
            # ✅ ওয়াটারমার্ক সহ PDF build
            doc.build(elements, onFirstPage=self.add_watermark_to_pdf, onLaterPages=self.add_watermark_to_pdf)
            
            # ফাইল ওপেন
            if os.path.exists(filename):
                os.startfile(filename)
            
            return True
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to generate salary slip: {str(e)}")
            return False

    def add_other_expense_popup(self):
        pop = ctk.CTkToplevel(self); pop.geometry("400x300"); pop.attributes("-topmost", True)
        tit = ctk.CTkEntry(pop, placeholder_text="Reason"); tit.pack(pady=10)
        amt = ctk.CTkEntry(pop, placeholder_text="Amount"); amt.pack(pady=10)
        def save():
            conn = sqlite3.connect(DB_PATH, timeout=5); conn.execute("INSERT INTO other_expenses (title, amount, date) VALUES (?,?,?)", (tit.get(), amt.get(), date.today().strftime("%Y-%m-%d"))); conn.commit(); conn.close(); pop.destroy(); self.show_finance()
        ctk.CTkButton(pop, text="Save", command=save).pack(); pop.grab_set()

    # --- স্টাফ মডিউল (ডার্ক মোড সাপোর্টেড আপডেট) ---
    def show_staff(self):
        """Display staff management with due salary tracking"""
        self.clear_container()
        
        # Current theme check
        is_dark = ctk.get_appearance_mode() == "Dark"
        bg_color = "#2b2b2b" if is_dark else "white"
        fg_color = "white" if is_dark else "black"
        table_bg = "#333333" if is_dark else "white"
        header_bg = "#404040" if is_dark else "#F3F4F6"
        
        # Header section with buttons
        header = ctk.CTkFrame(self.container, fg_color="transparent")
        header.pack(fill="x", pady=(0, 15))
        
        # Calculate Due Salary button
        ctk.CTkButton(
            header, 
            text="💰 Calculate Due Salary", 
            fg_color="#8B5CF6", 
            hover_color="#6D28D9", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.calculate_all_teacher_due
        ).pack(side="right", padx=5)
        
        # Pay Salary button
        ctk.CTkButton(
            header, 
            text="Pay Salary", 
            fg_color="#10B981", 
            hover_color="#059669", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.pay_salary_popup
        ).pack(side="right", padx=5)
        
        # Edit Staff button
        ctk.CTkButton(
            header, 
            text="Edit Staff", 
            fg_color="#F59E0B", 
            hover_color="#D97706", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=self.edit_staff_popup
        ).pack(side="right", padx=5)
        
        # Delete button
        ctk.CTkButton(
            header, 
            text="Delete", 
            fg_color="#EF4444", 
            hover_color="#B91C1C", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=lambda: self.delete_record("staff", "id")
        ).pack(side="right", padx=5)
        
        # Add Staff button
        ctk.CTkButton(
            header, 
            text="+ Add Staff", 
            fg_color="#3B82F6", 
            hover_color="#2563EB", 
            height=40, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            command=lambda: self.add_popup("staff", ("id", "name", "role", "salary"))
        ).pack(side="right", padx=5)
        
        # Staff table container
        self.staff_table_container = ctk.CTkFrame(
            self.container, 
            fg_color=table_bg, 
            corner_radius=15
        )
        self.staff_table_container.pack(fill="both", expand=True, padx=2, pady=5)
        
        # Create Treeview with updated columns
        from tkinter import ttk
        
        # Updated columns with Salary Type and Due Salary
        columns = ("ID", "Name", "Role", "Salary", "Salary Type", "Due Salary", "Last Payment")
        
        style = ttk.Style()
        style.theme_use("clam")
        
        # Dynamic style configuration
        style.configure("Treeview", 
                        background=table_bg, 
                        foreground=fg_color, 
                        fieldbackground=table_bg, 
                        borderwidth=0,
                        rowheight=35,
                        font=("Inter", 11))
        
        style.configure("Treeview.Heading", 
                        background=header_bg, 
                        foreground=fg_color, 
                        relief="flat",
                        font=("Inter", 12, "bold"))
        
        style.map("Treeview", 
                background=[("selected", "#3B82F6")],
                foreground=[("selected", "white")])
        
        # Create Treeview
        self.staff_tree = ttk.Treeview(self.staff_table_container, columns=columns, show="headings", height=18)
        
        # Column configurations - সব কলাম center align
        col_widths = [80, 150, 100, 100, 100, 120, 120]
        for col, width in zip(columns, col_widths):
            self.staff_tree.heading(col, text=col)
            self.staff_tree.column(col, anchor="center", width=width)  # সব কলাম center align
        
        # Scrollbar
        vsb = ttk.Scrollbar(self.staff_table_container, orient="vertical", command=self.staff_tree.yview)
        self.staff_tree.configure(yscrollcommand=vsb.set)
        
        # Grid layout
        self.staff_tree.grid(row=0, column=0, sticky="nsew", padx=15, pady=15)
        vsb.grid(row=0, column=1, sticky="ns", pady=15)
        
        self.staff_table_container.grid_rowconfigure(0, weight=1)
        self.staff_table_container.grid_columnconfigure(0, weight=1)
        
        # Bind double-click for payment history
        self.staff_tree.bind('<Double-1>', lambda e: self.handle_staff_action(e))
        
        # Refresh data
        self.refresh_staff_table()
        
    def delete_record(self, table_type, id_field):
        """রেকর্ড ডিলিট করার জেনেরিক ফাংশন"""
        try:
            if table_type == "staff":
                # স্টাফের জন্য staff_tree ব্যবহার করুন
                if not hasattr(self, 'staff_tree'):
                    messagebox.showerror("Error", "Staff table not found. Please refresh the page.")
                    return
                    
                selected = self.staff_tree.selection()
                if not selected:
                    messagebox.showwarning("Selection", "❌ Please select a staff member first")
                    return
                
                item_id = self.staff_tree.item(selected[0])['values'][0]
                table_name = "staff"
                refresh_func = self.refresh_staff_table
                
            elif table_type == "student":
                # স্টুডেন্টের জন্য tree ব্যবহার করুন
                if not hasattr(self, 'tree'):
                    messagebox.showerror("Error", "Student table not found. Please refresh the page.")
                    return
                    
                selected = self.tree.selection()
                if not selected:
                    messagebox.showwarning("Selection", "❌ Please select a student first")
                    return
                    
                item_id = self.tree.item(selected[0])['values'][0]
                table_name = "students"
                refresh_func = self.refresh_student_table
            else:
                messagebox.showerror("Error", f"Unknown table type: {table_type}")
                return
            
            # কনফার্মেশন
            if not messagebox.askyesno("Confirm Delete", f"Are you sure you want to delete this {table_type}? This action cannot be undone!"):
                return
            
            # ডাটাবেজ থেকে ডিলিট
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            
            try:
                # সম্পর্কিত রেকর্ড ডিলিট (ফরেন কি)
                if table_type == "staff":
                    cursor.execute("DELETE FROM salary_payments WHERE staff_id=?", (item_id,))
                elif table_type == "student":
                    cursor.execute("DELETE FROM attendance WHERE student_id=?", (item_id,))
                    cursor.execute("DELETE FROM marks WHERE student_id=?", (item_id,))
                    cursor.execute("DELETE FROM finance WHERE student_id=?", (item_id,))
                
                # মূল রেকর্ড ডিলিট
                cursor.execute(f"DELETE FROM {table_name} WHERE {id_field}=?", (item_id,))
                conn.commit()
                
                messagebox.showinfo("✅ Success", f"{table_type.capitalize()} deleted successfully!")
                
                # টেবিল রিফ্রেশ
                if refresh_func:
                    refresh_func()
                    
            except Exception as e:
                conn.rollback()
                messagebox.showerror("Database Error", f"Failed to delete: {str(e)}")
            finally:
                conn.close()
                
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred: {str(e)}")
        
    def refresh_staff_table(self):
        """Refresh staff table with due salary information"""
        
        # Clear table
        for item in self.staff_tree.get_children():
            self.staff_tree.delete(item)
        
        # Get current theme for text color
        is_dark = ctk.get_appearance_mode() == "Dark"
        fg_color = "white" if is_dark else "black"  # এই লাইনটি যোগ করা হয়েছে
        
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            
            # Get staff data with all information
            cursor.execute("""
                SELECT 
                    s.id, 
                    s.name, 
                    s.role, 
                    COALESCE(s.salary, 0) as salary,
                    COALESCE(s.salary_type, 'Monthly') as salary_type,
                    COALESCE(s.due_salary, 0) as due_salary,
                    (SELECT date FROM salary_payments 
                    WHERE staff_id = s.id 
                    ORDER BY date DESC LIMIT 1) as last_payment
                FROM staff s
                ORDER BY s.name
            """)
            
            staff_data = cursor.fetchall()
            conn.close()
            
            for staff in staff_data:
                staff_id, name, role, salary, salary_type, due_salary, last_payment = staff
                
                # Format salary
                salary_text = f"৳ {salary:,.2f}" if salary else "৳ 0.00"
                
                # Format due salary with color indication
                if due_salary > 0:
                    due_text = f"⚠️ ৳ {due_salary:,.2f}"
                    due_tag = 'due'
                elif due_salary < 0:
                    due_text = f"💰 ৳ {abs(due_salary):,.2f}"  # Overpaid/Advance
                    due_tag = 'overpaid'
                else:
                    due_text = "৳ 0.00"
                    due_tag = 'zero'
                
                # Format last payment
                payment_text = last_payment if last_payment else "No payment"
                
                # Insert into tree
                item_id = self.staff_tree.insert("", "end", values=(
                    staff_id,
                    name,
                    role,
                    salary_text,
                    salary_type,
                    due_text,
                    payment_text
                ))
                
                # Configure tags for color coding
                self.staff_tree.tag_configure('due', foreground='#EF4444', font=('Inter', 11, 'bold'))
                self.staff_tree.tag_configure('overpaid', foreground='#10B981', font=('Inter', 11, 'bold'))
                self.staff_tree.tag_configure('zero', foreground=fg_color)
                
                # Apply tag
                self.staff_tree.item(item_id, tags=(due_tag,))
                
                # Store staff ID for actions
                self.staff_tree.item(item_id, tags=(staff_id, name, due_tag))
                
        except Exception as e:
            print(f"Error loading staff: {e}")
            messagebox.showerror("Error", f"Failed to load staff data: {str(e)}")
            
    def calculate_all_teacher_due(self):
        """Calculate due salary for all teachers"""
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            
            # Get all teachers
            cursor.execute("""
                SELECT id FROM staff 
                WHERE role LIKE '%Teacher%' OR role LIKE '%Sir%' OR role LIKE '%Madam%'
            """)
            
            teachers = cursor.fetchall()
            conn.close()
            
            if not teachers:
                messagebox.showinfo("Info", "No teachers found in staff list")
                return
            
            total_due = 0
            teachers_updated = 0
            
            # Show progress
            progress = ctk.CTkToplevel(self)
            progress.title("Calculating Due Salary")
            progress.geometry("300x150")
            progress.attributes("-topmost", True)
            
            ctk.CTkLabel(
                progress,
                text="Calculating due salary...",
                font=("Inter", 14)
            ).pack(pady=20)
            
            progress_bar = ctk.CTkProgressBar(progress, width=250)
            progress_bar.pack(pady=10)
            progress_bar.set(0)
            
            progress.update()
            
            # Calculate for each teacher
            for i, teacher in enumerate(teachers):
                due = self.calculate_teacher_due(teacher[0])
                total_due += due
                teachers_updated += 1
                
                # Update progress
                progress_bar.set((i + 1) / len(teachers))
                progress.update()
            
            progress.destroy()
            
            # Refresh table
            self.refresh_staff_table()
            
            messagebox.showinfo(
                "Success", 
                f"✅ Due salary calculated for {teachers_updated} teachers\n\n"
                f"Total Due Amount: ৳ {total_due:,.2f}"
            )
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to calculate due: {str(e)}")

    def calculate_teacher_due(self, teacher_id, month=None, year=None):
        """Calculate due salary for a specific teacher"""
        from datetime import datetime
        
        if month is None:
            month = datetime.now().strftime("%B")
        if year is None:
            year = datetime.now().year
        
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            
            # Get teacher details
            cursor.execute("""
                SELECT id, name, salary_type, per_class_rate, salary 
                FROM staff WHERE id=?
            """, (teacher_id,))
            
            teacher = cursor.fetchone()
            if not teacher:
                return 0
            
            teacher_id, name, salary_type, per_class_rate, monthly_salary = teacher
            
            # Convert month name to month number
            month_num = datetime.strptime(month, "%B").strftime("%m")
            
            # Get total classes taken this month
            cursor.execute("""
                SELECT COALESCE(SUM(classes_taken), 0) 
                FROM teacher_attendance 
                WHERE teacher_id=? AND strftime('%m', date)=? AND strftime('%Y', date)=?
                AND status='Present'
            """, (teacher_id, month_num, str(year)))
            
            total_classes = cursor.fetchone()[0] or 0
            
            # Calculate salary based on type
            if salary_type == "Per Class" or salary_type == "PerClass":
                total_salary = total_classes * (per_class_rate or 0)
            else:  # Monthly
                # Count working days in month
                cursor.execute("""
                    SELECT COUNT(DISTINCT date) 
                    FROM teacher_attendance 
                    WHERE teacher_id=? AND strftime('%m', date)=? AND strftime('%Y', date)=?
                    AND status='Present'
                """, (teacher_id, month_num, str(year)))
                
                working_days = cursor.fetchone()[0] or 0
                
                # Get total days in month
                if month_num in ['01', '03', '05', '07', '08', '10', '12']:
                    total_days = 31
                elif month_num in ['04', '06', '09', '11']:
                    total_days = 30
                else:  # February
                    # Check leap year
                    if int(year) % 4 == 0 and (int(year) % 100 != 0 or int(year) % 400 == 0):
                        total_days = 29
                    else:
                        total_days = 28
                
                if working_days > 0 and monthly_salary > 0:
                    total_salary = (monthly_salary / total_days) * working_days
                else:
                    total_salary = 0
            
            # Get already paid amount for this month
            cursor.execute("""
                SELECT COALESCE(SUM(amount), 0) FROM salary_payments 
                WHERE staff_id=? AND month LIKE ? AND date LIKE ?
            """, (teacher_id, f"%{month}%", f"%{year}%"))
            
            paid_amount = cursor.fetchone()[0] or 0
            
            due_amount = total_salary - paid_amount
            
            # Update staff table due_salary
            cursor.execute("""
                UPDATE staff SET due_salary = ? WHERE id = ?
            """, (due_amount, teacher_id))
            
            # Update or insert into monthly summary
            cursor.execute("""
                INSERT OR REPLACE INTO monthly_salary_summary 
                (teacher_id, month, year, total_classes, per_class_rate, 
                monthly_salary, total_salary, paid_amount, due_amount, last_updated)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (teacher_id, month, int(year), total_classes, per_class_rate or 0,
                monthly_salary or 0, total_salary, paid_amount, due_amount,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            
            conn.commit()
            conn.close()
            
            return due_amount
            
        except Exception as e:
            print(f"Error calculating due for {teacher_id}: {e}")
            return 0

    def handle_staff_action(self, event):
        """স্টাফ টেবিলে ডাবল ক্লিক করলে পেমেন্ট হিস্ট্রি দেখান"""
        item = self.staff_tree.selection()
        if item:
            # আইটেম থেকে স্টাফ আইডি এবং নাম বের করা
            item_values = self.staff_tree.item(item[0], 'values')
            staff_id = item_values[0]  # ID
            staff_name = item_values[1]  # Name
            
            # পেমেন্ট হিস্ট্রি দেখান
            self.show_staff_payment_history(staff_id, staff_name)

    def edit_staff_popup(self):
        """Staff information edit popup with subject and phone fields"""
        sel = self.staff_tree.selection()
        if not sel:
            messagebox.showwarning("Selection", "❌ Please select a staff member first")
            return
        
        item = self.staff_tree.item(sel[0])['values']
        staff_id = str(item[0]).strip()
        
        conn = sqlite3.connect(DB_PATH, timeout=5)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM staff WHERE id=?", (staff_id,))
        d = cursor.fetchone()
        conn.close()
        
        if not d:
            self.refresh_staff_table()
            messagebox.showerror("Error", f"Staff with ID {staff_id} not found in database! Table refreshed.")
            return
        
        pop = ctk.CTkToplevel(self)
        pop.geometry("450x550")
        pop.title("Edit Staff Information")
        pop.attributes("-topmost", True)
        pop.resizable(True, True)
        
        # Center the window
        pop.update_idletasks()
        x = (pop.winfo_screenwidth() // 2) - (450 // 2)
        y = (pop.winfo_screenheight() // 2) - (550 // 2)
        pop.geometry(f"+{x}+{y}")
        
        # Header
        header_frame = ctk.CTkFrame(pop, fg_color="#3B82F6", height=40, corner_radius=0)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)
        
        ctk.CTkLabel(
            header_frame,
            text="✏️ Edit Staff Information",
            font=("Inter", 18, "bold"),
            text_color="white"
        ).pack(pady=8)
        
        # Main content frame
        main_frame = ctk.CTkFrame(pop, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=25, pady=15)
        
        # Create scrollable frame for form
        scroll_frame = ctk.CTkScrollableFrame(main_frame, fg_color="transparent", height=400)
        scroll_frame.pack(fill="both", expand=True)
        
        fields = [
            ("ID", "id", True),           # field name, db column, readonly
            ("Name", "name", False),
            ("Role", "role", False),
            ("Salary", "salary", False),
            ("Subject", "subject", False),
            ("Phone", "phone", False),
            ("Salary Type", "salary_type", False),
            ("Per Class Rate", "per_class_rate", False)
        ]
        
        entries = {}
        
        for i, (label, field, readonly) in enumerate(fields):
            # Frame for each field
            field_frame = ctk.CTkFrame(scroll_frame, fg_color="transparent")
            field_frame.pack(fill="x", pady=5)
            
            # Label
            ctk.CTkLabel(
                field_frame,
                text=f"{label}:",
                font=("Inter", 12, "bold"),
                text_color=("gray20", "gray70"),
                width=100,
                anchor="w"
            ).pack(side="left", padx=(0, 10))
            
            # Value/Entry
            if readonly:
                # Read-only label for ID
                value_label = ctk.CTkLabel(
                    field_frame,
                    text=str(d[i]),
                    font=("Inter", 12),
                    text_color=("#3B82F6", "#60A5FA"),
                    anchor="w"
                )
                value_label.pack(side="left", fill="x", expand=True)
                entries[field] = str(d[i])  # Store value for reference
            else:
                if field == "salary_type":
                    # Combo box for salary type
                    salary_types = ["Monthly", "Per Class", "Contractual", "Hourly"]
                    entry = ctk.CTkComboBox(
                        field_frame,
                        values=salary_types,
                        width=250,
                        height=35,
                        font=("Inter", 12),
                        dropdown_font=("Inter", 12),
                        fg_color=("white", "#2D2D2D"),
                        border_color=("#E5E7EB", "#404040"),
                        button_color="#3B82F6",
                        button_hover_color="#2563EB"
                    )
                    entry.pack(side="left", fill="x", expand=True)
                    entry.set(d[i] if i < len(d) and d[i] else "Monthly")
                    entries[field] = entry
                    
                elif field == "per_class_rate":
                    # Entry for per class rate
                    entry = ctk.CTkEntry(
                        field_frame,
                        width=250,
                        height=35,
                        font=("Inter", 12),
                        fg_color=("white", "#2D2D2D"),
                        border_color=("#E5E7EB", "#404040")
                    )
                    entry.pack(side="left", fill="x", expand=True)
                    entry.insert(0, str(d[i]) if i < len(d) and d[i] else "0")
                    entries[field] = entry
                    
                else:
                    # Regular entry
                    entry = ctk.CTkEntry(
                        field_frame,
                        width=250,
                        height=35,
                        font=("Inter", 12),
                        fg_color=("white", "#2D2D2D"),
                        border_color=("#E5E7EB", "#404040")
                    )
                    entry.pack(side="left", fill="x", expand=True)
                    entry.insert(0, d[i] if i < len(d) and d[i] else "")
                    entries[field] = entry
        
        # Button frame
        button_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        button_frame.pack(fill="x", pady=(15, 5))
        
        def update_staff():
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                # Get values from entries
                name = entries["name"].get()
                role = entries["role"].get()
                salary = entries["salary"].get()
                subject = entries["subject"].get()
                phone = entries["phone"].get()
                salary_type = entries["salary_type"].get() if "salary_type" in entries else "Monthly"
                per_class_rate = entries["per_class_rate"].get() if "per_class_rate" in entries else "0"
                
                # Validation
                if not name or not role:
                    messagebox.showwarning("Warning", "Name and Role are required!")
                    return
                
                try:
                    salary_float = float(salary) if salary else 0
                    per_class_rate_float = float(per_class_rate) if per_class_rate else 0
                except ValueError:
                    messagebox.showwarning("Warning", "Please enter valid numbers for salary fields!")
                    return
                
                # Update query
                cursor.execute("""
                    UPDATE staff SET 
                        name=?, 
                        role=?, 
                        salary=?, 
                        subject=?, 
                        phone=?, 
                        salary_type=?, 
                        per_class_rate=?
                    WHERE id=?
                """, (name, role, salary_float, subject, phone, salary_type, per_class_rate_float, staff_id))
                
                conn.commit()
                conn.close()
                
                pop.destroy()
                self.refresh_staff_table()
                messagebox.showinfo("Success", f"✅ Staff {name} updated successfully!")
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to update: {str(e)}")
        
        # Update button
        ctk.CTkButton(
            button_frame,
            text="💾 Update Staff",
            command=update_staff,
            fg_color="#10B981",
            hover_color="#059669",
            height=40,
            font=("Inter", 13, "bold"),
            corner_radius=8
        ).pack(side="left", padx=(0, 10), fill="x", expand=True)
        
        # Cancel button
        ctk.CTkButton(
            button_frame,
            text="✖ Cancel",
            command=pop.destroy,
            fg_color="#EF4444",
            hover_color="#DC2626",
            height=40,
            font=("Inter", 13, "bold"),
            corner_radius=8
        ).pack(side="right", fill="x", expand=True)
        
    # এটি আপনার মেইন ক্লাসের ভেতর অন্যান্য মেথডের সাথে থাকবে
    def send_absent_sms(self, student_id, student_name, phone):
        # ডাটাবেজ থেকে সকল প্যারামিটার সংগ্রহ
        url      = self.get_config("sms_api_url")
        req_type = self.get_config("sms_req_type")
        api_key  = self.get_config("sms_api_key")
        secret   = self.get_config("sms_sec_key")
        caller   = self.get_config("sms_caller_id")
        to_param = self.get_config("sms_to_user")
        msg_param= self.get_config("sms_msg_content")
        hash_val = self.get_config("sms_hash")

        # প্রয়োজনীয় তথ্য না থাকলে অপারেশন বন্ধ করবে
        if not url or not api_key:
            print("SMS Error: API URL or Key is missing in settings.")
            return

        # মেসেজ কন্টেন্ট তৈরি
        message = f"সম্মানিত অভিভাবক, আপনার সন্তান {student_name} আজ বিদ্যালয়ে অনুপস্থিত।"
        
        # আপনার ইমেজের ফরম্যাট অনুযায়ী ডাইনামিক পে-লোড তৈরি
        payload = {
            "requestType": req_type,
            "apikey": api_key,
            "secretkey": secret,
            "callerID": caller,
            to_param: str(phone),      # ডাইনামিক 'To' প্যারামিটার
            msg_param: message,        # ডাইনামিক 'Content' প্যারামিটার
            "hash": hash_val
        }

        def perform_request():
            try:
                import requests
                # JSON ফরম্যাটে POST রিকোয়েস্ট পাঠানো হচ্ছে
                response = requests.post(url, json=payload, timeout=15)
                
                # টার্মিনালে রেসপন্স প্রিন্ট করা (যাতে আপনি চেক করতে পারেন)
                print(f"--- SMS Debug Info ---")
                print(f"Status Code: {response.status_code}")
                print(f"Response: {response.text}")
                print(f"-----------------------")
                
            except Exception as e:
                print(f"SMS Request Failed: {e}")

        # সফটওয়্যার যেন হ্যাং না হয় সেজন্য আলাদা থ্রেডে পাঠানো
        import threading
        threading.Thread(target=perform_request, daemon=True).start()
        
    def send_result_sms(self, student_name, phone, exam_name, total_marks, grade):
        api_url = self.db_helper.get_config("sms_api_url")
        if api_url:
            msg = f"রেজাল্ট: {student_name}, পরীক্ষা: {exam_name}, নম্বর: {total_marks}, গ্রেড: {grade}।"
            # এখানেও 'phone' ব্যবহার করা হয়েছে
            final_url = api_url.replace("{number}", str(phone)).replace("{message}", msg)
            try:
                import requests
                requests.get(final_url, timeout=5)
            except Exception as e:
                print(f"SMS Error: {e}")
                
    def get_student_contact(self, student_id):
        try:
            # আপনার কোডের DB_PATH ব্যবহার করা হচ্ছে
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            # আপনার টেবিলের কলামের নাম 'phone' অনুযায়ী
            cursor.execute("SELECT name, phone FROM students WHERE id=?", (student_id,))
            result = cursor.fetchone()
            conn.close()
            
            if result:
                return {"name": result[0], "phone": result[1]}
            return None
        except Exception as e:
            messagebox.showerror("Database Error", f"Error fetching student: {str(e)}")
            return None

    def pay_salary_popup(self):
        """Staff salary payment popup with due amount"""
        sel = self.staff_tree.selection()
        if not sel:
            messagebox.showwarning("Selection", "❌ Please select a staff member first")
            return
            
        item = self.staff_tree.item(sel[0])['values']
        sid = str(item[0]).strip()
        s_name = item[1]
        
        # Get current due from database
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            cursor.execute("SELECT due_salary, salary_type, per_class_rate FROM staff WHERE id=?", (sid,))
            staff_info = cursor.fetchone()
            conn.close()
            
            if staff_info:
                due_amount = staff_info[0] or 0
                salary_type = staff_info[1] or "Monthly"
                per_class_rate = staff_info[2] or 0
            else:
                due_amount = 0
                salary_type = "Monthly"
                per_class_rate = 0
        except:
            due_amount = 0
            salary_type = "Monthly"
            per_class_rate = 0

        pop = ctk.CTkToplevel(self)
        pop.geometry("450x500")
        pop.title("Salary Payment")
        pop.attributes("-topmost", True)
        pop.resizable(True, True)
        
        # Center window
        pop.update_idletasks()
        x = (pop.winfo_screenwidth() // 2) - (450 // 2)
        y = (pop.winfo_screenheight() // 2) - (500 // 2)
        pop.geometry(f"+{x}+{y}")
        
        # Header
        header_frame = ctk.CTkFrame(pop, fg_color="#10B981", height=50, corner_radius=0)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)
        
        ctk.CTkLabel(
            header_frame,
            text=f"💰 Pay Salary to {s_name}",
            font=("Inter", 18, "bold"),
            text_color="white"
        ).pack(pady=10)
        
        # Main frame
        main_frame = ctk.CTkFrame(pop, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=25, pady=20)
        
        # Staff info
        info_frame = ctk.CTkFrame(main_frame, fg_color=("#EFF6FF", "#1E293B"), corner_radius=8)
        info_frame.pack(fill="x", pady=(0, 15))
        
        ctk.CTkLabel(
            info_frame,
            text=f"Staff ID: {sid}",
            font=("Inter", 12),
            text_color=("gray20", "gray70")
        ).pack(anchor="w", padx=15, pady=(10, 2))
        
        ctk.CTkLabel(
            info_frame,
            text=f"Salary Type: {salary_type}",
            font=("Inter", 12),
            text_color=("gray20", "gray70")
        ).pack(anchor="w", padx=15, pady=(2, 2))
        
        if salary_type == "Per Class" or salary_type == "PerClass":
            ctk.CTkLabel(
                info_frame,
                text=f"Per Class Rate: ৳ {per_class_rate:,.2f}",
                font=("Inter", 12),
                text_color=("gray20", "gray70")
            ).pack(anchor="w", padx=15, pady=(2, 10))
        
        # Due amount warning
        if due_amount > 0:
            due_frame = ctk.CTkFrame(info_frame, fg_color="#FEE2E2", corner_radius=5)
            due_frame.pack(fill="x", padx=15, pady=(5, 10))
            
            ctk.CTkLabel(
                due_frame,
                text=f"⚠️ Due Amount: ৳ {due_amount:,.2f}",
                font=("Inter", 14, "bold"),
                text_color="#DC2626"
            ).pack(pady=8)
        elif due_amount < 0:
            due_frame = ctk.CTkFrame(info_frame, fg_color="#DCFCE7", corner_radius=5)
            due_frame.pack(fill="x", padx=15, pady=(5, 10))
            
            ctk.CTkLabel(
                due_frame,
                text=f"💰 Advance: ৳ {abs(due_amount):,.2f}",
                font=("Inter", 14, "bold"),
                text_color="#059669"
            ).pack(pady=8)
        
        # Month entry
        ctk.CTkLabel(
            main_frame,
            text="Month (e.g., January 2024):",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70"),
            anchor="w"
        ).pack(anchor="w", pady=(5, 2))
        
        month_entry = ctk.CTkEntry(
            main_frame,
            placeholder_text="Month Year",
            height=38,
            font=("Inter", 12)
        )
        month_entry.pack(fill="x", pady=(0, 15))
        from datetime import datetime
        current_month = datetime.now().strftime("%B %Y")
        month_entry.insert(0, current_month)
        
        # Amount entry
        ctk.CTkLabel(
            main_frame,
            text="Amount (৳):",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70"),
            anchor="w"
        ).pack(anchor="w", pady=(5, 2))
        
        amount_entry = ctk.CTkEntry(
            main_frame,
            placeholder_text="Enter amount",
            height=38,
            font=("Inter", 12)
        )
        amount_entry.pack(fill="x", pady=(0, 15))
        if due_amount > 0:
            amount_entry.insert(0, str(due_amount))
        else:
            amount_entry.insert(0, "0")
        
        def confirm_pay():
            staff_month = month_entry.get().strip()
            staff_amount = amount_entry.get().strip()

            if not staff_month or not staff_amount:
                messagebox.showwarning("Warning", "❌ Please fill in all fields!")
                return

            try:
                staff_amount_float = float(staff_amount)
            except ValueError:
                messagebox.showwarning("Warning", "❌ Please enter a valid amount!")
                return

            if staff_amount_float <= 0:
                messagebox.showwarning("Warning", "❌ Amount must be greater than zero!")
                return

            today = date.today().strftime("%Y-%m-%d")
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                # Insert payment record
                cursor.execute(
                    "INSERT INTO salary_payments (staff_id, amount, month, date) VALUES (?,?,?,?)",
                    (sid, staff_amount_float, staff_month, today)
                )
                
                # Recalculate due after payment
                month_parts = staff_month.split()
                if len(month_parts) == 2:
                    month_name = month_parts[0]
                    year = month_parts[1]
                    
                    # Get teacher details for recalculation
                    cursor.execute("""
                        SELECT salary_type, per_class_rate, salary 
                        FROM staff WHERE id=?
                    """, (sid,))
                    teacher = cursor.fetchone()
                    
                    if teacher:
                        salary_type, per_class_rate, monthly_salary = teacher
                        
                        # Get total classes for the month
                        from datetime import datetime
                        month_num = datetime.strptime(month_name, "%B").strftime("%m")
                        
                        cursor.execute("""
                            SELECT SUM(classes_taken) 
                            FROM teacher_attendance 
                            WHERE teacher_id=? AND strftime('%m', date)=? AND strftime('%Y', date)=?
                            AND status='Present'
                        """, (sid, month_num, year))
                        
                        total_classes = cursor.fetchone()[0] or 0
                        
                        # Calculate total salary
                        if salary_type == "Per Class" or salary_type == "PerClass":
                            total_salary = total_classes * (per_class_rate or 0)
                        else:
                            # Count working days
                            cursor.execute("""
                                SELECT COUNT(DISTINCT date) 
                                FROM teacher_attendance 
                                WHERE teacher_id=? AND strftime('%m', date)=? AND strftime('%Y', date)=?
                                AND status='Present'
                            """, (sid, month_num, year))
                            
                            working_days = cursor.fetchone()[0] or 0
                            
                            # Get total days in month
                            if month_num in ['01', '03', '05', '07', '08', '10', '12']:
                                total_days = 31
                            elif month_num in ['04', '06', '09', '11']:
                                total_days = 30
                            else:
                                # February
                                if int(year) % 4 == 0 and (int(year) % 100 != 0 or int(year) % 400 == 0):
                                    total_days = 29
                                else:
                                    total_days = 28
                            
                            if working_days > 0 and monthly_salary > 0:
                                total_salary = (monthly_salary / total_days) * working_days
                            else:
                                total_salary = 0
                        
                        # Get total paid for this month
                        cursor.execute("""
                            SELECT COALESCE(SUM(amount), 0) FROM salary_payments 
                            WHERE staff_id=? AND month LIKE ? AND date LIKE ?
                        """, (sid, f"%{month_name}%", f"%{year}%"))
                        
                        paid_amount = cursor.fetchone()[0] or 0
                        
                        # Calculate new due
                        new_due = total_salary - paid_amount
                        
                        # Update staff due_salary
                        cursor.execute("""
                            UPDATE staff SET due_salary = ? WHERE id = ?
                        """, (new_due, sid))
                        
                        # Update monthly summary
                        cursor.execute("""
                            INSERT OR REPLACE INTO monthly_salary_summary 
                            (teacher_id, month, year, total_classes, per_class_rate, 
                            monthly_salary, total_salary, paid_amount, due_amount, last_updated)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (sid, month_name, int(year), total_classes, per_class_rate or 0,
                            monthly_salary or 0, total_salary, paid_amount, new_due,
                            datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                
                conn.commit()
                conn.close()
                
                messagebox.showinfo("Success", f"✅ {s_name} - Payment completed successfully\nAmount: ৳ {staff_amount_float:,.2f}")
                
            except Exception as e:
                messagebox.showerror("Error", f"⛔ Error: {e}")
                return
            
            pop.destroy()
            
            # Refresh staff table
            self.refresh_staff_table()
            
            # Recalculate all due to be sure
            self.calculate_all_teacher_due()

            if messagebox.askyesno("Print Salary Slip", "Do you want to print this salary slip?"):
                self.print_salary_slip(sid, s_name, staff_amount, staff_month)
        
        # Button frame
        button_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        button_frame.pack(fill="x", pady=(15, 5))
        
        ctk.CTkButton(
            button_frame,
            text="✅ Confirm Payment",
            command=confirm_pay,
            fg_color="#10B981",
            hover_color="#059669",
            height=40,
            font=("Inter", 13, "bold"),
            corner_radius=8
        ).pack(side="left", padx=(0, 10), fill="x", expand=True)
        
        ctk.CTkButton(
            button_frame,
            text="✖ Cancel",
            command=pop.destroy,
            fg_color="#EF4444",
            hover_color="#DC2626",
            height=40,
            font=("Inter", 13, "bold"),
            corner_radius=8
        ).pack(side="right", fill="x", expand=True)
        
    def show_attendance(self):
        """Display attendance management interface with tabs for Students and Teachers"""
        self.clear_container()
        
        # Configure container grid for proper layout
        self.container.grid_columnconfigure(0, weight=1)
        self.container.grid_rowconfigure(0, weight=1)
        
        # Create main frame
        main_frame = ctk.CTkFrame(self.container, fg_color="transparent")
        main_frame.grid(row=0, column=0, sticky="nsew")
        main_frame.grid_columnconfigure(0, weight=1)
        main_frame.grid_rowconfigure(1, weight=1)
        
        # ========== Create TabView ==========
        tabview = ctk.CTkTabview(
            main_frame,
            fg_color="transparent",
            segmented_button_fg_color=("#E5E7EB", "#2D2D2D"),
            segmented_button_selected_color="#3B82F6",
            segmented_button_selected_hover_color="#2563EB",
            text_color=("gray20", "gray70"),
            corner_radius=10
        )
        tabview.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        tabview.grid_columnconfigure(0, weight=1)
        tabview.grid_rowconfigure(0, weight=1)
        
        # Add tabs
        student_tab = tabview.add("👥 Student Attendance")
        teacher_tab = tabview.add("👨‍🏫 Teacher Attendance")
        
        # Configure tabs for expansion
        student_tab.grid_columnconfigure(0, weight=1)
        student_tab.grid_rowconfigure(1, weight=1)
        teacher_tab.grid_columnconfigure(0, weight=1)
        teacher_tab.grid_rowconfigure(1, weight=1)
        
        # ========== STUDENT ATTENDANCE TAB (Original Code) ==========
        
        # Header Section for Student
        student_header = ctk.CTkFrame(student_tab, fg_color=self.CARD_DARK, corner_radius=10)
        student_header.grid(row=0, column=0, padx=10, pady=(10, 15), sticky="ew")
        student_header.grid_columnconfigure(4, weight=1)
        
        ctk.CTkLabel(
            student_header, 
            text="📋 Student Attendance Management", 
            font=("Inter", 20, "bold"),
            text_color=self.TEXT_PRIMARY
        ).grid(row=0, column=0, padx=20, pady=15, sticky="w")
        
        # Date Selection for Student
        student_date_frame = ctk.CTkFrame(student_header, fg_color="transparent")
        student_date_frame.grid(row=0, column=1, padx=5, pady=15, sticky="e")
        
        ctk.CTkLabel(
            student_date_frame,
            text="Date:",
            font=("Inter", 14),
            text_color=self.TEXT_SECONDARY
        ).pack(side="left", padx=2)
        
        from tkcalendar import DateEntry
        import tkinter as tk
        
        student_date_entry = DateEntry(
            student_date_frame,
            width=10,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd'
        )
        student_date_entry.pack(side="left", padx=2)
        
        # Class Filter for Student
        student_class_var = tk.StringVar(value="All Classes")
        student_class_menu = ctk.CTkOptionMenu(
            student_date_frame,
            values=["All Classes", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"],
            variable=student_class_var,
            fg_color=self.ACCENT_BLUE,
            button_color=self.ACCENT_BLUE,
            width=100
        )
        student_class_menu.pack(side="left", padx=5)
        
        # Refresh Button for Student
        student_btn_refresh = ctk.CTkButton(
            student_date_frame,
            text="🔄",
            width=40,
            fg_color=self.ACCENT_BLUE,
            hover_color="#1E4A8F"
        )
        student_btn_refresh.pack(side="left", padx=2)
        
        # Action Buttons for Student
        student_action_frame = ctk.CTkFrame(student_header, fg_color="transparent")
        student_action_frame.grid(row=0, column=2, padx=10, pady=15, sticky="e")
        
        student_btn_mark_all = ctk.CTkButton(
            student_action_frame,
            text="✅ Mark All Present",
            fg_color="#8B5CF6",
            hover_color="#6D28D9",
            width=130
        )
        student_btn_mark_all.pack(side="left", padx=5)
        
        student_btn_save = ctk.CTkButton(
            student_action_frame,
            text="💾 Save",
            fg_color="#10B981",
            hover_color="#059669",
            width=100
        )
        student_btn_save.pack(side="left", padx=5)
        
        # Main Content - Student Attendance Table
        student_table_frame = ctk.CTkFrame(student_tab, fg_color=self.CARD_DARK, corner_radius=10)
        student_table_frame.grid(row=1, column=0, padx=10, pady=0, sticky="nsew")
        student_table_frame.grid_rowconfigure(0, weight=1)
        student_table_frame.grid_columnconfigure(0, weight=1)
        
        # Tree container for Student
        student_tree_container = ctk.CTkFrame(student_table_frame, fg_color="#1E1E2E", corner_radius=8, border_width=2, border_color="#2D3748")
        student_tree_container.grid(row=0, column=0, padx=15, pady=15, sticky="nsew")
        student_tree_container.grid_rowconfigure(0, weight=1)
        student_tree_container.grid_columnconfigure(0, weight=1)
        
        # Tree frame for Student
        student_tree_frame = ctk.CTkFrame(student_tree_container, fg_color="transparent")
        student_tree_frame.grid(row=0, column=0, padx=2, pady=2, sticky="nsew")
        student_tree_frame.grid_rowconfigure(0, weight=1)
        student_tree_frame.grid_columnconfigure(0, weight=1)
        
        # Style for Student Treeview
        style = ttk.Style()
        style.theme_use('clam')
        
        style.configure(
            "StudentAttendance.Treeview",
            background="#1E1E2E",
            foreground="#E6EDF3",
            fieldbackground="#1E1E2E",
            borderwidth=1,
            relief="solid",
            font=('Inter', 11)
        )
        style.configure(
            "StudentAttendance.Treeview.Heading",
            background="#2D3748",
            foreground="#E6EDF3",
            relief="solid",
            borderwidth=1,
            font=('Inter', 12, 'bold')
        )
        style.map(
            "StudentAttendance.Treeview",
            background=[('selected', '#58A6FF')],
            foreground=[('selected', '#FFFFFF')]
        )
        
        # Create Student Treeview
        student_tree = ttk.Treeview(
            student_tree_frame,
            columns=("ID", "Name", "Class", "Status", "Remarks"),
            show="tree headings",
            style="StudentAttendance.Treeview",
            height=20
        )
        
        # Configure Student columns
        student_tree.column("#0", width=50, minwidth=50, anchor="center")
        student_tree.column("ID", width=120, minwidth=100, anchor="center")
        student_tree.column("Name", width=200, minwidth=150, anchor="w")
        student_tree.column("Class", width=100, minwidth=80, anchor="center")
        student_tree.column("Status", width=150, minwidth=120, anchor="center")
        student_tree.column("Remarks", width=200, minwidth=150, anchor="w")
        
        # Set Student headings
        student_tree.heading("#0", text="SL", anchor="center")
        student_tree.heading("ID", text="Student ID", anchor="center")
        student_tree.heading("Name", text="Student Name", anchor="center")
        student_tree.heading("Class", text="Class", anchor="center")
        student_tree.heading("Status", text="Attendance Status", anchor="center")
        student_tree.heading("Remarks", text="Remarks", anchor="center")
        
        # Add scrollbars for Student
        student_vsb = ttk.Scrollbar(student_tree_frame, orient="vertical", command=student_tree.yview)
        student_hsb = ttk.Scrollbar(student_tree_frame, orient="horizontal", command=student_tree.xview)
        student_tree.configure(yscrollcommand=student_vsb.set, xscrollcommand=student_hsb.set)
        
        # Grid layout for Student
        student_tree.grid(row=0, column=0, sticky="nsew")
        student_vsb.grid(row=0, column=1, sticky="ns")
        student_hsb.grid(row=1, column=0, sticky="ew")
        
        # Student status change function
        def student_on_status_click(event):
            try:
                selected_items = student_tree.selection()
                if not selected_items:
                    return
                    
                item = selected_items[0]
                col = student_tree.identify_column(event.x)
                
                if col == '#4':  # Status column
                    current_values = student_tree.item(item, "values")
                    if len(current_values) >= 4:
                        # Create popup menu
                        popup_menu = tk.Menu(self, tearoff=0, bg="#2D3748", fg="#E6EDF3", 
                                        activebackground="#58A6FF", activeforeground="white")
                        
                        status_options = ["Present", "Absent", "Late", "Holiday", "Leave"]
                        
                        def set_status(status):
                            values = list(student_tree.item(item, "values"))
                            values[3] = status
                            student_tree.item(item, values=values)
                            popup_menu.destroy()
                        
                        for status in status_options:
                            popup_menu.add_command(label=status, command=lambda s=status: set_status(s))
                        
                        popup_menu.tk_popup(event.x_root, event.y_root)
            except Exception as e:
                print(f"Error in status click: {e}")
        
        student_tree.bind("<Double-1>", student_on_status_click)
        student_tree.bind("<Button-3>", student_on_status_click)
        
        # Student Status bar
        student_status_frame = ctk.CTkFrame(student_tab, fg_color=self.CARD_DARK, corner_radius=10, height=40)
        student_status_frame.grid(row=2, column=0, padx=10, pady=(15, 10), sticky="ew")
        student_status_frame.grid_columnconfigure(0, weight=1)
        
        student_status_label = ctk.CTkLabel(
            student_status_frame,
            text="📊 Ready",
            font=("Inter", 12),
            text_color=self.TEXT_SECONDARY
        )
        student_status_label.grid(row=0, column=0, padx=15, pady=10, sticky="w")
        
        student_instruction_label = ctk.CTkLabel(
            student_status_frame,
            text="Double-click or Right-click on Status to change | Click Save to store",
            font=("Inter", 12),
            text_color=self.ACCENT_BLUE
        )
        student_instruction_label.grid(row=0, column=1, padx=15, pady=10, sticky="e")
        
        # ========== TEACHER ATTENDANCE TAB ==========
        
        # Header Section for Teacher
        teacher_header = ctk.CTkFrame(teacher_tab, fg_color=self.CARD_DARK, corner_radius=10)
        teacher_header.grid(row=0, column=0, padx=10, pady=(10, 15), sticky="ew")
        teacher_header.grid_columnconfigure(4, weight=1)
        
        ctk.CTkLabel(
            teacher_header, 
            text="👨‍🏫 Teacher Attendance Management", 
            font=("Inter", 20, "bold"),
            text_color=self.TEXT_PRIMARY
        ).grid(row=0, column=0, padx=20, pady=15, sticky="w")
        
        # Date Selection for Teacher
        teacher_date_frame = ctk.CTkFrame(teacher_header, fg_color="transparent")
        teacher_date_frame.grid(row=0, column=1, padx=5, pady=15, sticky="e")
        
        ctk.CTkLabel(
            teacher_date_frame,
            text="Date:",
            font=("Inter", 14),
            text_color=self.TEXT_SECONDARY
        ).pack(side="left", padx=2)
        
        teacher_date_entry = DateEntry(
            teacher_date_frame,
            width=10,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd'
        )
        teacher_date_entry.pack(side="left", padx=2)
        
        # Subject Filter for Teacher
        teacher_subject_var = tk.StringVar(value="All Subjects")
        teacher_subject_menu = ctk.CTkOptionMenu(
            teacher_date_frame,
            values=["All Subjects", "Math", "English", "Science", "Bangla", "Religion", "ICT", "Physics", "Chemistry", "Biology"],
            variable=teacher_subject_var,
            fg_color=self.ACCENT_BLUE,
            button_color=self.ACCENT_BLUE,
            width=120
        )
        teacher_subject_menu.pack(side="left", padx=5)
        
        # Refresh Button for Teacher
        teacher_btn_refresh = ctk.CTkButton(
            teacher_date_frame,
            text="🔄",
            width=40,
            fg_color=self.ACCENT_BLUE,
            hover_color="#1E4A8F"
        )
        teacher_btn_refresh.pack(side="left", padx=2)
        
        # Action Buttons for Teacher
        teacher_action_frame = ctk.CTkFrame(teacher_header, fg_color="transparent")
        teacher_action_frame.grid(row=0, column=2, padx=10, pady=15, sticky="e")
        
        teacher_btn_mark_all = ctk.CTkButton(
            teacher_action_frame,
            text="✅ All Present",
            fg_color="#10B981",
            hover_color="#059669",
            width=100
        )
        teacher_btn_mark_all.pack(side="left", padx=5)
        
        teacher_btn_save = ctk.CTkButton(
            teacher_action_frame,
            text="💾 Save",
            fg_color="#3B82F6",
            hover_color="#2563EB",
            width=80
        )
        teacher_btn_save.pack(side="left", padx=5)
        
        # Main Content - Teacher Attendance Table
        teacher_table_frame = ctk.CTkFrame(teacher_tab, fg_color=self.CARD_DARK, corner_radius=10)
        teacher_table_frame.grid(row=1, column=0, padx=10, pady=0, sticky="nsew")
        teacher_table_frame.grid_rowconfigure(0, weight=1)
        teacher_table_frame.grid_columnconfigure(0, weight=1)
        
        # Tree container for Teacher
        teacher_tree_container = ctk.CTkFrame(teacher_table_frame, fg_color="#1E1E2E", corner_radius=8, border_width=2, border_color="#2D3748")
        teacher_tree_container.grid(row=0, column=0, padx=15, pady=15, sticky="nsew")
        teacher_tree_container.grid_rowconfigure(0, weight=1)
        teacher_tree_container.grid_columnconfigure(0, weight=1)
        
        # Tree frame for Teacher
        teacher_tree_frame = ctk.CTkFrame(teacher_tree_container, fg_color="transparent")
        teacher_tree_frame.grid(row=0, column=0, padx=2, pady=2, sticky="nsew")
        teacher_tree_frame.grid_rowconfigure(0, weight=1)
        teacher_tree_frame.grid_columnconfigure(0, weight=1)
        
        # Style for Teacher Treeview
        style.configure(
            "TeacherAttendance.Treeview",
            background="#1E1E2E",
            foreground="#E6EDF3",
            fieldbackground="#1E1E2E",
            borderwidth=1,
            relief="solid",
            font=('Inter', 11)
        )
        style.configure(
            "TeacherAttendance.Treeview.Heading",
            background="#2D3748",
            foreground="#E6EDF3",
            relief="solid",
            borderwidth=1,
            font=('Inter', 12, 'bold')
        )
        style.map(
            "TeacherAttendance.Treeview",
            background=[('selected', '#58A6FF')],
            foreground=[('selected', '#FFFFFF')]
        )
        
        # Create Teacher Treeview
        teacher_columns = ("ID", "Name", "Subject", "Phone", "Check-In", "Check-Out", "Classes", "Status")
        teacher_tree = ttk.Treeview(
            teacher_tree_frame,
            columns=teacher_columns,
            show="headings",
            style="TeacherAttendance.Treeview",
            height=20
        )
        
        # Configure Teacher columns
        col_widths = [60, 150, 100, 100, 80, 80, 60, 100]
        for col, width in zip(teacher_columns, col_widths):
            teacher_tree.heading(col, text=col, anchor="center")
            teacher_tree.column(col, anchor="center", width=width)
        
        # Add scrollbars for Teacher
        teacher_vsb = ttk.Scrollbar(teacher_tree_frame, orient="vertical", command=teacher_tree.yview)
        teacher_hsb = ttk.Scrollbar(teacher_tree_frame, orient="horizontal", command=teacher_tree.xview)
        teacher_tree.configure(yscrollcommand=teacher_vsb.set, xscrollcommand=teacher_hsb.set)
        
        # Grid layout for Teacher
        teacher_tree.grid(row=0, column=0, sticky="nsew")
        teacher_vsb.grid(row=0, column=1, sticky="ns")
        teacher_hsb.grid(row=1, column=0, sticky="ew")
        
        # ========== TEACHER STATUS BAR ==========
        teacher_status_frame = ctk.CTkFrame(teacher_tab, fg_color=self.CARD_DARK, corner_radius=10, height=40)
        teacher_status_frame.grid(row=2, column=0, padx=10, pady=(15, 10), sticky="ew")
        teacher_status_frame.grid_columnconfigure(0, weight=1)
        
        teacher_status_label = ctk.CTkLabel(
            teacher_status_frame,
            text="📊 Ready",
            font=("Inter", 12),
            text_color=self.TEXT_SECONDARY
        )
        teacher_status_label.grid(row=0, column=0, padx=15, pady=10, sticky="w")
        
        teacher_instruction_label = ctk.CTkLabel(
            teacher_status_frame,
            text="Double-click on any cell to edit | Right-click on Status to change",
            font=("Inter", 12),
            text_color=self.ACCENT_BLUE
        )
        teacher_instruction_label.grid(row=0, column=1, padx=15, pady=10, sticky="e")
        
        # ========== TEACHER CELL EDITING FUNCTION (ডাবল ক্লিক) ==========
        def edit_teacher_cell(event):
            """Allow editing of Check-In, Check-Out, and Classes columns with double-click"""
            try:
                # Identify which column was clicked
                region = teacher_tree.identify_region(event.x, event.y)
                if region != "cell":
                    return
                    
                column = teacher_tree.identify_column(event.x)
                item = teacher_tree.identify_row(event.y)
                
                if not item:
                    return
                
                # Column mapping: 
                # Check-In is column #5, Check-Out is column #6, Classes is column #7
                editable_cols = {'#5': 4, '#6': 5, '#7': 6}  # column index in values list
                
                if column in editable_cols:
                    col_index = editable_cols[column]
                    
                    # Get current value
                    current_values = teacher_tree.item(item, "values")
                    current_value = current_values[col_index] if col_index < len(current_values) else ""
                    
                    # Get cell position
                    x, y, width, height = teacher_tree.bbox(item, column=column)
                    
                    # Create entry for editing
                    entry = tk.Entry(teacher_tree, bg="#2D3748", fg="#E6EDF3", font=('Inter', 11))
                    entry.place(x=x, y=y, width=width, height=height)
                    entry.insert(0, current_value)
                    entry.select_range(0, tk.END)
                    entry.focus()
                    
                    def save_edit(event=None):
                        new_value = entry.get().strip()
                        values = list(teacher_tree.item(item, "values"))
                        
                        # Validate based on column
                        if column == '#7':  # Classes column - should be number
                            try:
                                if new_value:
                                    int(new_value)  # Test if it's a number
                                values[col_index] = new_value
                            except ValueError:
                                # If not a valid number, keep old value
                                values[col_index] = current_value
                                messagebox.showwarning("Warning", "Please enter a valid number for Classes!")
                        else:
                            # Check-In/Check-Out - any text allowed
                            values[col_index] = new_value
                        
                        teacher_tree.item(item, values=values)
                        entry.destroy()
                    
                    entry.bind('<Return>', save_edit)
                    entry.bind('<FocusOut>', save_edit)
                    entry.bind('<Escape>', lambda e: entry.destroy())
                    
            except Exception as e:
                print(f"Edit error: {e}")
        
        # ========== TEACHER STATUS CHANGE FUNCTION (রাইট ক্লিক) ==========
        def teacher_status_change(event):
            """Handle status change for teachers with right-click"""
            try:
                # Identify which column was clicked
                region = teacher_tree.identify_region(event.x, event.y)
                if region != "cell":
                    return
                    
                column = teacher_tree.identify_column(event.x)
                item = teacher_tree.identify_row(event.y)
                
                if not item:
                    return
                
                # Check if it's the Status column (#8)
                if column == '#8':  # Status column (8th column)
                    current_values = teacher_tree.item(item, "values")
                    if len(current_values) >= 8:
                        # Create popup menu
                        popup_menu = tk.Menu(self, tearoff=0, bg="#2D3748", fg="#E6EDF3", 
                                        activebackground="#58A6FF", activeforeground="white")
                        
                        status_options = ["Present", "Absent", "Leave", "Holiday"]
                        
                        def set_status(status):
                            values = list(teacher_tree.item(item, "values"))
                            values[7] = status
                            teacher_tree.item(item, values=values)
                            popup_menu.destroy()
                        
                        for status in status_options:
                            popup_menu.add_command(label=status, command=lambda s=status: set_status(s))
                        
                        popup_menu.tk_popup(event.x_root, event.y_root)
            except Exception as e:
                print(f"Error in teacher status change: {e}")
        
        # Bind events
        teacher_tree.bind('<Double-1>', edit_teacher_cell)      # Double-click for editing
        teacher_tree.bind('<Button-3>', teacher_status_change)  # Right-click for status change
        
        # ========== STUDENT FUNCTIONS ==========
        def load_student_attendance():
            """Load student attendance data"""
            selected_date = student_date_entry.get()
            selected_class = student_class_var.get()
            
            # Clear existing items
            for item in student_tree.get_children():
                student_tree.delete(item)
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                # Build query based on class filter
                if selected_class == "All Classes":
                    cursor.execute("SELECT id, name, class FROM students ORDER BY class, name")
                else:
                    cursor.execute("SELECT id, name, class FROM students WHERE class=? ORDER BY name", (selected_class,))
                
                students = cursor.fetchall()
                
                # Get existing attendance for the date
                cursor.execute("SELECT student_id, status FROM attendance WHERE date=?", (selected_date,))
                attendance_dict = {row[0]: row[1] for row in cursor.fetchall()}
                
                # Insert students into treeview
                for idx, (student_id, name, student_class) in enumerate(students, 1):
                    status = attendance_dict.get(student_id, "Not Marked")
                    remarks = ""
                    
                    # Color coding based on status
                    tags = ()
                    if status == "Present":
                        tags = ('present',)
                    elif status == "Absent":
                        tags = ('absent',)
                    elif status == "Late":
                        tags = ('late',)
                    
                    student_tree.insert("", "end", text=str(idx), 
                                    values=(student_id, name, student_class, status, remarks),
                                    tags=tags)
                
                conn.close()
                
                # Configure tags
                student_tree.tag_configure('present', background='#dcfce7', foreground='#166534')
                student_tree.tag_configure('absent', background='#fee2e2', foreground='#b91c1c')
                student_tree.tag_configure('late', background='#fef9c3', foreground='#854d0e')
                
                # Update status label
                student_status_label.configure(
                    text=f"📊 Total: {len(students)} students | Date: {selected_date} | Class: {selected_class}"
                )
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to load student attendance: {str(e)}")
        
        def mark_all_students_present():
            """Mark all students as present"""
            try:
                count = 0
                for item in student_tree.get_children():
                    values = list(student_tree.item(item, "values"))
                    if len(values) >= 4:
                        values[3] = "Present"
                        student_tree.item(item, values=values)
                        count += 1
                messagebox.showinfo("Success", f"✅ {count} students marked as Present")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to mark all present: {str(e)}")
        
        def save_student_attendance():
            """Save student attendance to database"""
            selected_date = student_date_entry.get()
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                saved_count = 0
                for item in student_tree.get_children():
                    values = student_tree.item(item, "values")
                    if len(values) >= 4:
                        student_id = values[0]
                        status = values[3]
                        
                        if status and status != "Not Marked":
                            cursor.execute("""
                                INSERT OR REPLACE INTO attendance (student_id, date, status) 
                                VALUES (?, ?, ?)
                            """, (student_id, selected_date, status))
                            saved_count += 1
                
                conn.commit()
                conn.close()
                
                messagebox.showinfo("Success", f"✅ Student attendance saved for {saved_count} students")
                load_student_attendance()  # Refresh
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save student attendance: {str(e)}")
        
        # ========== TEACHER FUNCTIONS ==========
        def load_teacher_attendance():
            """Load teacher attendance data"""
            selected_date = teacher_date_entry.get()
            subject_filter = teacher_subject_var.get()
            
            # Clear existing items
            for item in teacher_tree.get_children():
                teacher_tree.delete(item)
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                # Get all teachers (those with Teacher/Sir/Madam in role)
                cursor.execute("""
                    SELECT id, name, COALESCE(subject, 'N/A') as subject, COALESCE(phone, 'N/A') as phone 
                    FROM staff 
                    WHERE role LIKE '%Teacher%' OR role LIKE '%Sir%' OR role LIKE '%Madam%' OR role LIKE '%Staff%'
                    ORDER BY name
                """)
                
                teachers = cursor.fetchall()
                
                # Get today's attendance for teachers
                try:
                    cursor.execute("""
                        SELECT teacher_id, check_in_time, check_out_time, classes_taken, status 
                        FROM teacher_attendance 
                        WHERE date = ?
                    """, (selected_date,))
                    
                    attendance_dict = {}
                    for row in cursor.fetchall():
                        attendance_dict[row[0]] = {
                            'check_in': row[1] or '--:--',
                            'check_out': row[2] or '--:--',
                            'classes': row[3] or 0,
                            'status': row[4] or 'Not Marked'
                        }
                except sqlite3.OperationalError:
                    # teacher_attendance table might not exist yet
                    attendance_dict = {}
                
                # Insert teachers into treeview
                for teacher in teachers:
                    teacher_id, name, subject, phone = teacher
                    att = attendance_dict.get(teacher_id, {})
                    
                    status = att.get('status', 'Not Marked')
                    check_in = att.get('check_in', '--:--')
                    check_out = att.get('check_out', '--:--')
                    classes = att.get('classes', 0)
                    
                    # Color coding based on status
                    tags = ()
                    if status == "Present":
                        tags = ('present',)
                    elif status == "Absent":
                        tags = ('absent',)
                    elif status == "Leave":
                        tags = ('leave',)
                    
                    teacher_tree.insert("", "end", 
                                    values=(teacher_id, name, subject or 'N/A', phone or 'N/A', 
                                            check_in, check_out, classes, status),
                                    tags=tags)
                
                conn.close()
                
                # Configure tags
                teacher_tree.tag_configure('present', background='#dcfce7', foreground='#166534')
                teacher_tree.tag_configure('absent', background='#fee2e2', foreground='#b91c1c')
                teacher_tree.tag_configure('leave', background='#fef9c3', foreground='#854d0e')
                
                # Update status label
                teacher_status_label.configure(
                    text=f"📊 Total Teachers: {len(teachers)} | Date: {selected_date}"
                )
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to load teacher attendance: {str(e)}")
        
        def mark_all_teachers_present():
            """Mark all teachers as present with default values"""
            try:
                count = 0
                import datetime
                current_time = datetime.datetime.now().strftime("%I:%M %p")
                
                for item in teacher_tree.get_children():
                    values = list(teacher_tree.item(item, "values"))
                    if len(values) >= 8:
                        values[4] = current_time  # Check-In
                        values[5] = '--:--'       # Check-Out
                        values[6] = 1              # Default 1 class
                        values[7] = "Present"
                        teacher_tree.item(item, values=values)
                        count += 1
                messagebox.showinfo("Success", f"✅ {count} teachers marked as Present")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to mark all present: {str(e)}")
        
        def save_teacher_attendance():
            """Save teacher attendance to database"""
            selected_date = teacher_date_entry.get()
            
            try:
                conn = sqlite3.connect(DB_PATH, timeout=5)
                cursor = conn.cursor()
                
                # Create teacher_attendance table if not exists
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS teacher_attendance (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        teacher_id TEXT,
                        date TEXT,
                        check_in_time TEXT,
                        check_out_time TEXT,
                        classes_taken INTEGER DEFAULT 0,
                        status TEXT DEFAULT 'Present',
                        remarks TEXT,
                        FOREIGN KEY (teacher_id) REFERENCES staff(id),
                        UNIQUE(teacher_id, date)
                    )
                """)
                
                saved_count = 0
                for item in teacher_tree.get_children():
                    values = teacher_tree.item(item, "values")
                    if len(values) >= 8:
                        teacher_id = values[0]
                        check_in = values[4] if values[4] != '--:--' else None
                        check_out = values[5] if values[5] != '--:--' else None
                        
                        try:
                            classes = int(values[6]) if values[6] else 0
                        except:
                            classes = 0
                        
                        status = values[7]
                        
                        if status and status != "Not Marked":
                            cursor.execute("""
                                INSERT OR REPLACE INTO teacher_attendance 
                                (teacher_id, date, check_in_time, check_out_time, classes_taken, status) 
                                VALUES (?, ?, ?, ?, ?, ?)
                            """, (teacher_id, selected_date, check_in, check_out, classes, status))
                            saved_count += 1
                
                conn.commit()
                conn.close()
                
                messagebox.showinfo("Success", f"✅ Teacher attendance saved for {saved_count} teachers")
                load_teacher_attendance()  # Refresh
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save teacher attendance: {str(e)}")
        
        # ========== BUTTON COMMANDS ==========
        student_btn_refresh.configure(command=load_student_attendance)
        student_btn_mark_all.configure(command=mark_all_students_present)
        student_btn_save.configure(command=save_student_attendance)
        
        teacher_btn_refresh.configure(command=load_teacher_attendance)
        teacher_btn_mark_all.configure(command=mark_all_teachers_present)
        teacher_btn_save.configure(command=save_teacher_attendance)
        
        # ========== LOAD INITIAL DATA ==========
        from datetime import date
        today = str(date.today())
        student_date_entry.set_date(today)
        teacher_date_entry.set_date(today)
        
        load_student_attendance()
        load_teacher_attendance()
        
        # ✅ তারিখ পরিবর্তন হলে আপনাআপনি load হবে
        student_date_entry.bind("<<DateEntrySelected>>", lambda e: load_student_attendance())
        teacher_date_entry.bind("<<DateEntrySelected>>", lambda e: load_teacher_attendance())
        
        # ========== STORE REFERENCES ==========
        self.student_attendance_tree = student_tree
        self.teacher_attendance_tree = teacher_tree
        self.teacher_status_label = teacher_status_label
            
    def set_config(self, key, value):
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT)")
        cursor.execute("INSERT OR REPLACE INTO config VALUES (?, ?)", (key, value))
        conn.commit()
        conn.close()

    def get_config(self, key):
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM config WHERE key=?", (key,))
            res = cursor.fetchone()
            conn.close()
            return res[0] if res else ""
        except:
            return ""

    def show_settings(self):
        # ১. পারমিশন চেক (আপনার লজিক অপরিবর্তিত)
        if hasattr(self, 'user_role') and self.user_role == "Operator":
            messagebox.showwarning("Access Denied", "⛔ Admin restricted: This section is only accessible to admin users.")
            return

        self.clear_container()
        
        # ========== মেইন কন্টেইনার (স্ক্রল ছাড়া) ==========
        self.settings_main = ctk.CTkFrame(self.container, fg_color="transparent")
        self.settings_main.pack(fill="both", expand=True, padx=25, pady=25)
        
        # হেডার
        header_frame = ctk.CTkFrame(self.settings_main, fg_color="transparent")
        header_frame.pack(fill="x", pady=(0, 25))
        
        ctk.CTkLabel(header_frame, text="⚙️ Settings", 
                    font=("Inter", 32, "bold"), 
                    text_color=self.ACCENT_BLUE).pack(side="left")
        
        # ========== কন্টেন্ট এরিয়া (বাটন বা ফর্ম দেখানোর জন্য) ==========
        self.settings_content = ctk.CTkFrame(self.settings_main, fg_color="transparent")
        self.settings_content.pack(fill="both", expand=True)
        
        # ব্যাক বাটন (ডিফল্টভাবে লুকানো)
        self.back_btn = ctk.CTkButton(
            self.settings_main,
            text="← Back to Settings Menu",
            font=("Inter", 14, "bold"),
            fg_color=self.ACCENT_BLUE,
            hover_color="#388BFD",
            height=40,
            corner_radius=8,
            command=self.show_settings_menu
        )
        
        # ডিফল্টভাবে মেনু দেখান
        self.show_settings_menu()
        
        # লাইসেন্স ইনফো দেখাতে চাইলে:
        if hasattr(self, 'user_role') and self.user_role == "Admin":
            license_info = license_manager.get_license_info_display()
            if license_info["valid"]:
                # লাইসেন্স ইনফো দেখান
                pass
            
    def show_license_info(self):
        """লাইসেন্স তথ্য দেখান"""
        # ব্যাক বাটন দেখান
        self.back_btn.pack(pady=(0, 15))
        
        # আগের কন্টেন্ট ক্লিয়ার
        for widget in self.settings_content.winfo_children():
            widget.destroy()
        
        # লাইসেন্স ফ্রেম
        license_frame = ctk.CTkFrame(self.settings_content, fg_color=("white", self.CARD_DARK), corner_radius=15)
        license_frame.pack(fill="both", expand=True, padx=10, pady=10)
        
        # হেডার
        header_frame = ctk.CTkFrame(license_frame, fg_color="transparent")
        header_frame.pack(fill="x", padx=20, pady=(15, 10))
        
        ctk.CTkLabel(
            header_frame,
            text="🔐 License Information",
            font=("Inter", 20, "bold"),
            text_color=self.ACCENT_BLUE
        ).pack(side="left")
        
        # লাইসেন্স তথ্য আনা
        try:
            license_info = license_manager.get_license_info_display()
        except:
            license_info = {"valid": False, "message": "Could not retrieve license info"}
        
        # তথ্য ফ্রেম
        info_frame = ctk.CTkFrame(license_frame, fg_color=("gray95", self.BG_DARK), corner_radius=10)
        info_frame.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        
        if license_info["valid"]:
            data = license_info["data"]
            
            # দুই কলামে তথ্য দেখানো
            col_frame = ctk.CTkFrame(info_frame, fg_color="transparent")
            col_frame.pack(fill="x", padx=20, pady=20)
            
            col_frame.grid_columnconfigure(0, weight=1)
            col_frame.grid_columnconfigure(1, weight=1)
            
            # বাম কলাম
            left_labels = [
                ("Customer:", data['customer']),
                ("License ID:", data['license_id']),
                ("Issued:", data['issued']),
            ]
            
            for i, (label, value) in enumerate(left_labels):
                ctk.CTkLabel(
                    col_frame,
                    text=label,
                    font=("Inter", 12, "bold"),
                    text_color=self.ACCENT_BLUE
                ).grid(row=i, column=0, sticky="w", pady=5, padx=(0, 10))
                
                ctk.CTkLabel(
                    col_frame,
                    text=value,
                    font=("Inter", 12),
                    text_color=("gray20", self.TEXT_PRIMARY)
                ).grid(row=i, column=1, sticky="w", pady=5)
            
            # ডান কলাম
            right_labels = [
                ("Expires:", data['expires']),
                ("Days Left:", f"{data['days_left']} days"),
                ("Version:", data['features']['version']),
            ]
            
            for i, (label, value) in enumerate(right_labels):
                ctk.CTkLabel(
                    col_frame,
                    text=label,
                    font=("Inter", 12, "bold"),
                    text_color=self.ACCENT_BLUE
                ).grid(row=i, column=2, sticky="w", pady=5, padx=(20, 10))
                
                ctk.CTkLabel(
                    col_frame,
                    text=value,
                    font=("Inter", 12),
                    text_color=("gray20", self.TEXT_PRIMARY)
                ).grid(row=i, column=3, sticky="w", pady=5)
            
            # ফিচার লিমিট
            features_frame = ctk.CTkFrame(info_frame, fg_color="transparent")
            features_frame.pack(fill="x", padx=20, pady=(0, 20))
            
            ctk.CTkLabel(
                features_frame,
                text="Features:",
                font=("Inter", 12, "bold"),
                text_color=self.ACCENT_BLUE
            ).pack(anchor="w")
            
            features_text = f"Max Students: {data['features']['max_students']} | Max Staff: {data['features']['max_staff']}"
            ctk.CTkLabel(
                features_frame,
                text=features_text,
                font=("Inter", 12),
                text_color=("gray20", self.TEXT_PRIMARY)
            ).pack(anchor="w", pady=(5, 0))
            
        else:
            ctk.CTkLabel(
                info_frame,
                text=f"❌ {license_info['message']}",
                font=("Inter", 14),
                text_color="#EF4444"
            ).pack(pady=50)

    def show_settings_menu(self):
        """সেটিংস মেনু দেখান - সব অপশন সহ (কম্প্যাক্ট ভার্সন)"""
        # আগের কন্টেন্ট ক্লিয়ার
        for widget in self.settings_content.winfo_children():
            widget.destroy()
        
        # ব্যাক বাটন লুকান
        self.back_btn.pack_forget()
        
        # মেনু কার্ড - প্যাডিং কমানো হলো
        menu_frame = ctk.CTkFrame(self.settings_content, fg_color="transparent")
        menu_frame.pack(fill="both", expand=True, padx=5, pady=5)
        
        # তিন কলামে বাটন (এক পৃষ্ঠায় সব দেখানোর জন্য)
        menu_frame.grid_columnconfigure(0, weight=1)
        menu_frame.grid_columnconfigure(1, weight=1)
        menu_frame.grid_columnconfigure(2, weight=1)
        
        # ✅ সব সেটিংস অপশন একসাথে
        settings_options = [
            {
                "title": "🏫 School Branding",
                "description": "School name, address & contact",
                "icon": "🏛️",
                "color": "#3B82F6",
                "command": self.show_branding_settings,
                "admin_only": False
            },
            {
                "title": "💧 Watermark Settings",
                "description": "PDF watermark text & opacity",
                "icon": "💧",
                "color": "#8B5CF6",
                "command": self.watermark_settings_popup,
                "admin_only": False
            },
            {
                "title": "🔐 User Access Control",
                "description": "Passwords & permissions",
                "icon": "👥",
                "color": "#10B981",
                "command": self.show_user_settings,
                "admin_only": True
            },
            {
                "title": "🎨 Appearance",
                "description": "Theme & dark/light mode",
                "icon": "🎨",
                "color": "#EC4899",
                "command": self.show_theme_settings,
                "admin_only": False
            },
            {
                "title": "📡 SMS API Settings",
                "description": "SMS gateway configuration",
                "icon": "📱",
                "color": "#F59E0B",
                "command": self.show_sms_settings,
                "admin_only": True
            },
            {
                "title": "🔑 License Info",
                "description": "License details & expiry",
                "icon": "🔐",
                "color": "#6B7280",
                "command": self.show_license_info,
                "admin_only": True
            },
            {
                "title": "👨‍💻 Developer Info",
                "description": "Contact & system info",
                "icon": "💻",
                "color": "#64748B",
                "command": self.show_developer_info,
                "admin_only": False
            },
            {
                "title": "🗑️ Data Management",
                "description": "Delete fee, expense or attendance records",
                "icon": "🗑️",
                "color": "#EF4444",
                "command": self.show_data_management,
                "admin_only": True
            }
        ]
        
        # অ্যাডমিন চেক
        is_admin = hasattr(self, 'user_role') and self.user_role == "Admin"
        
        # বাটন তৈরি (ছোট সাইজ)
        visible_options = [opt for opt in settings_options if not opt.get('admin_only', False) or is_admin]
        
        for i, option in enumerate(visible_options):
            row = i // 3
            col = i % 3
            
            # ছোট কার্ড
            card = ctk.CTkFrame(
                menu_frame,
                fg_color=("white", "#161B22"),
                corner_radius=10,
                border_width=1,
                border_color=("#E5E7EB", "#2D2D2D"),
                height=120  # ফিক্সড হাইট
            )
            card.grid(row=row, column=col, padx=5, pady=5, sticky="nsew")
            card.grid_propagate(False)  # সাইজ ফিক্সড রাখতে
            
            # কন্টেন্ট ফ্রেম
            content = ctk.CTkFrame(card, fg_color="transparent")
            content.pack(fill="both", expand=True, padx=8, pady=8)
            
            # হেডার (আইকন + টাইটেল)
            header = ctk.CTkFrame(content, fg_color="transparent", height=20)
            header.pack(fill="x", pady=(0, 3))
            header.pack_propagate(False)
            
            ctk.CTkLabel(
                header,
                text=f"{option['icon']} {option['title']}",
                font=("Inter", 11, "bold"),
                text_color=option['color']
            ).pack(anchor="w")
            
            # ডেসক্রিপশন (ছোট ফন্ট)
            ctk.CTkLabel(
                content,
                text=option['description'],
                font=("Inter", 9),
                text_color=("gray50", "gray40"),
                wraplength=150,
                justify="left"
            ).pack(anchor="w", pady=(0, 5))
            
            # কনফিগার বাটন (ছোট)
            ctk.CTkButton(
                content,
                text="Configure →",
                command=option['command'],
                fg_color=option['color'],
                hover_color=option['color'],
                height=24,
                corner_radius=5,
                font=("Inter", 9, "bold")
            ).pack(anchor="e")
        
        # লাইসেন্স ইনফো (ছোট কার্ড) - শুধু অ্যাডমিনের জন্য
        if is_admin:
            try:
                license_info = license_manager.get_license_info_display()
                if license_info["valid"]:
                    license_card = ctk.CTkFrame(
                        menu_frame,
                        fg_color=("#EFF6FF", "#1E293B"),
                        corner_radius=8,
                        height=30
                    )
                    license_card.grid(row=(len(visible_options)+2)//3, column=0, columnspan=3, 
                                     padx=5, pady=5, sticky="ew")
                    license_card.grid_propagate(False)
                    
                    ctk.CTkLabel(
                        license_card,
                        text=f"🔐 {license_info['data']['customer']} | Expires: {license_info['data']['expires']} | {license_info['data']['days_left']} days left",
                        font=("Inter", 9),
                        text_color=("#1E40AF", "#93C5FD")
                    ).pack(expand=True)
            except:
                pass

    def show_branding_settings(self):
        """স্কুল ব্র্যান্ডিং সেটিংস দেখান (আপনার পুরোনো লজিক)"""
        # কন্টেন্ট এরিয়া ক্লিয়ার
        for widget in self.settings_content.winfo_children():
            widget.destroy()
        
        # ব্যাক বাটন দেখান
        self.back_btn.pack(pady=(0, 20))
        
        # ডাটাবেজ থেকে ব্র্যান্ডিং তথ্য আনা
        conn = sqlite3.connect(DB_PATH, timeout=5)
        info = conn.execute("SELECT name, address, contact FROM school_info WHERE id=1").fetchone()
        conn.close()
        
        # ব্র্যান্ডিং কার্ড
        branding_card = ctk.CTkFrame(self.settings_content, fg_color=("white", self.CARD_DARK), corner_radius=15)
        branding_card.pack(fill="x", pady=(0, 20))
        
        # হেডার
        header_frame = ctk.CTkFrame(branding_card, fg_color="transparent")
        header_frame.pack(fill="x", padx=20, pady=(15, 10))
        
        ctk.CTkLabel(header_frame, text="🏫 School Branding Settings", 
                    font=("Inter", 20, "bold"), 
                    text_color=self.ACCENT_BLUE).pack(side="left")
        
        # ফর্ম
        form_frame = ctk.CTkFrame(branding_card, fg_color="transparent")
        form_frame.pack(fill="x", padx=20, pady=(0, 20))
        
        # স্কুলের নাম
        ctk.CTkLabel(form_frame, text="School Name:", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).pack(anchor="w", pady=(5, 2))
        n = ctk.CTkEntry(form_frame, width=480, height=40, corner_radius=8,
                        fg_color=("white", self.CARD_DARK), 
                        border_color=("#D1D5DB", "#30363D"),
                        text_color=("black", self.TEXT_PRIMARY))
        n.insert(0, info[0] if info else "")
        n.pack(fill="x", pady=(0, 10))
        
        # ঠিকানা
        ctk.CTkLabel(form_frame, text="Address:", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).pack(anchor="w", pady=(5, 2))
        a = ctk.CTkEntry(form_frame, width=480, height=40, corner_radius=8,
                        fg_color=("white", self.CARD_DARK), 
                        border_color=("#D1D5DB", "#30363D"),
                        text_color=("black", self.TEXT_PRIMARY))
        a.insert(0, info[1] if info else "")
        a.pack(fill="x", pady=(0, 10))
        
        # কন্টাক্ট
        ctk.CTkLabel(form_frame, text="Contact No:", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).pack(anchor="w", pady=(5, 2))
        c = ctk.CTkEntry(form_frame, width=480, height=40, corner_radius=8,
                        fg_color=("white", self.CARD_DARK), 
                        border_color=("#D1D5DB", "#30363D"),
                        text_color=("black", self.TEXT_PRIMARY))
        c.insert(0, info[2] if info else "")
        c.pack(fill="x", pady=(0, 10))
        
        def save_branding():
            conn = sqlite3.connect(DB_PATH, timeout=5)
            conn.execute("UPDATE school_info SET name=?, address=?, contact=? WHERE id=1", 
                        (n.get(), a.get(), c.get()))
            conn.commit()
            conn.close()
            messagebox.showinfo("Success", "✅ Branding Updated Successfully!")
        
        ctk.CTkButton(form_frame, text="Update Branding", command=save_branding, 
                    fg_color="#10B981", hover_color="#059669", 
                    height=40, corner_radius=8, font=("Inter", 13, "bold")).pack(pady=10)

    def show_sms_settings(self):
        """SMS API সেটিংস দেখান - স্ক্রোল ও বাটন ফিক্স করা হয়েছে"""
        
        # কন্টেন্ট এরিয়া ক্লিয়ার
        for widget in self.settings_content.winfo_children():
            widget.destroy()
        
        # ব্যাক বাটন দেখান (Settings Menu-এ ফিরে যেতে)
        self.back_btn.configure(
            text="← Back to Settings Menu",
            command=self.show_settings_menu
        )
        self.back_btn.pack(pady=(0, 20), anchor="w", padx=20)
        
        # ⭐⭐⭐ স্ক্রোলযোগ্য ফ্রেম যোগ করুন ⭐⭐⭐
        scroll_frame = ctk.CTkScrollableFrame(
            self.settings_content,
            fg_color="transparent"
        )
        scroll_frame.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        
        # SMS কার্ড (এখন স্ক্রোল ফ্রেমের ভিতরে)
        sms_card = ctk.CTkFrame(scroll_frame, fg_color=("white", self.CARD_DARK), corner_radius=15)
        sms_card.pack(fill="x", pady=(0, 20))
        
        # হেডার
        header_frame = ctk.CTkFrame(sms_card, fg_color="transparent")
        header_frame.pack(fill="x", padx=20, pady=(15, 10))
        
        ctk.CTkLabel(header_frame, text="📡 Advanced SMS API Settings", 
                    font=("Inter", 20, "bold"), 
                    text_color=self.ACCENT_BLUE).pack(side="left")
        
        # ফর্ম
        form_frame = ctk.CTkFrame(sms_card, fg_color="transparent")
        form_frame.pack(fill="x", padx=20, pady=(0, 20))
        
        def create_api_input(parent, label_text, config_key, default_val):
            ctk.CTkLabel(parent, text=label_text, font=("Inter", 12), 
                        text_color=("gray40", self.TEXT_SECONDARY)).pack(anchor="w", pady=(5, 2))
            
            entry = ctk.CTkEntry(parent, width=480, height=40, corner_radius=8,
                                fg_color=("white", self.CARD_DARK), 
                                border_color=("#D1D5DB", "#30363D"),
                                text_color=("black", self.TEXT_PRIMARY))
            val = self.get_config(config_key) if hasattr(self, 'get_config') else ""
            entry.insert(0, val if val else default_val)
            entry.pack(fill="x", pady=(0, 10))
            return entry
        
        # API ফিল্ডস
        url_e = create_api_input(form_frame, "🔗 API Endpoint URL:", "sms_api_url", "https://api.sms.com/send")
        type_e = create_api_input(form_frame, "⚙️ Request Type:", "sms_req_type", "json")
        
        # ২ কলামে বাকি ফিল্ড
        col_frame = ctk.CTkFrame(form_frame, fg_color="transparent")
        col_frame.pack(fill="x", pady=5)
        
        # ২ কলামের গ্রিড কনফিগারেশন
        col_frame.grid_columnconfigure(0, weight=1, pad=5)
        col_frame.grid_columnconfigure(1, weight=1, pad=5)
        
        # কলাম ১
        ctk.CTkLabel(col_frame, text="🔑 API Key:", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).grid(row=0, column=0, sticky="w", pady=(5, 2))
        
        key_e = ctk.CTkEntry(col_frame, height=40, corner_radius=8,
                            fg_color=("white", self.CARD_DARK), 
                            border_color=("#D1D5DB", "#30363D"),
                            text_color=("black", self.TEXT_PRIMARY))
        key_e.insert(0, self.get_config("sms_api_key") if hasattr(self, 'get_config') else "apikey")
        key_e.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        
        ctk.CTkLabel(col_frame, text="🛡️ Secret Key:", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).grid(row=2, column=0, sticky="w", pady=(5, 2))
        
        secret_e = ctk.CTkEntry(col_frame, height=40, corner_radius=8,
                                fg_color=("white", self.CARD_DARK), 
                                border_color=("#D1D5DB", "#30363D"),
                                text_color=("black", self.TEXT_PRIMARY))
        secret_e.insert(0, self.get_config("sms_sec_key") if hasattr(self, 'get_config') else "secretkey")
        secret_e.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        
        ctk.CTkLabel(col_frame, text="📞 From (Caller ID):", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).grid(row=4, column=0, sticky="w", pady=(5, 2))
        
        caller_e = ctk.CTkEntry(col_frame, height=40, corner_radius=8,
                                fg_color=("white", self.CARD_DARK), 
                                border_color=("#D1D5DB", "#30363D"),
                                text_color=("black", self.TEXT_PRIMARY))
        caller_e.insert(0, self.get_config("sms_caller_id") if hasattr(self, 'get_config') else "callerID")
        caller_e.grid(row=5, column=0, sticky="ew", pady=(0, 10))
        
        # কলাম ২
        ctk.CTkLabel(col_frame, text="👤 To (Recipient):", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).grid(row=0, column=1, sticky="w", pady=(5, 2))
        
        user_e = ctk.CTkEntry(col_frame, height=40, corner_radius=8,
                            fg_color=("white", self.CARD_DARK), 
                            border_color=("#D1D5DB", "#30363D"),
                            text_color=("black", self.TEXT_PRIMARY))
        user_e.insert(0, self.get_config("sms_to_user") if hasattr(self, 'get_config') else "toUser")
        user_e.grid(row=1, column=1, sticky="ew", pady=(0, 10))
        
        ctk.CTkLabel(col_frame, text="💬 Content (Message):", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).grid(row=2, column=1, sticky="w", pady=(5, 2))
        
        content_e = ctk.CTkEntry(col_frame, height=40, corner_radius=8,
                                fg_color=("white", self.CARD_DARK), 
                                border_color=("#D1D5DB", "#30363D"),
                                text_color=("black", self.TEXT_PRIMARY))
        content_e.insert(0, self.get_config("sms_msg_content") if hasattr(self, 'get_config') else "messageContent")
        content_e.grid(row=3, column=1, sticky="ew", pady=(0, 10))
        
        ctk.CTkLabel(col_frame, text="🔒 Hash Key:", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).grid(row=4, column=1, sticky="w", pady=(5, 2))
        
        hash_e = ctk.CTkEntry(col_frame, height=40, corner_radius=8,
                            fg_color=("white", self.CARD_DARK), 
                            border_color=("#D1D5DB", "#30363D"),
                            text_color=("black", self.TEXT_PRIMARY))
        hash_e.insert(0, self.get_config("sms_hash") if hasattr(self, 'get_config') else "hash")
        hash_e.grid(row=5, column=1, sticky="ew", pady=(0, 10))
        
        def save_api_settings():
            if hasattr(self, 'set_config'):
                self.set_config("sms_api_url", url_e.get().strip())
                self.set_config("sms_req_type", type_e.get().strip())
                self.set_config("sms_api_key", key_e.get().strip())
                self.set_config("sms_sec_key", secret_e.get().strip())
                self.set_config("sms_caller_id", caller_e.get().strip())
                self.set_config("sms_to_user", user_e.get().strip())
                self.set_config("sms_msg_content", content_e.get().strip())
                self.set_config("sms_hash", hash_e.get().strip())
            messagebox.showinfo("Success", "✅ SMS API settings saved!")
        
        # বাটন ফ্রেম
        btn_frame = ctk.CTkFrame(form_frame, fg_color="transparent")
        btn_frame.pack(fill="x", pady=20)
        
        # Save বাটন
        save_btn = ctk.CTkButton(
            btn_frame, 
            text="💾 Save SMS API Settings", 
            command=save_api_settings, 
            fg_color=self.ACCENT_BLUE, 
            hover_color="#388BFD", 
            height=45, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            width=220
        )
        save_btn.pack(side="left", padx=(0, 10))
        
        # Test SMS Popup ফাংশন
        def open_test_sms_popup():
            test_pop = ctk.CTkToplevel(self)
            test_pop.title("Test SMS")
            test_pop.geometry("400x350")
            test_pop.attributes("-topmost", True)
            test_pop.configure(fg_color=("white", self.BG_DARK))
            test_pop.grab_set()
            
            pop_frame = ctk.CTkFrame(test_pop, fg_color="transparent")
            pop_frame.pack(expand=True, fill="both", padx=30, pady=30)
            
            ctk.CTkLabel(
                pop_frame, 
                text="📱 Send Test SMS", 
                font=("Inter", 20, "bold"), 
                text_color=self.ACCENT_BLUE
            ).pack(pady=(0, 20))
            
            ctk.CTkLabel(
                pop_frame, 
                text="Recipient Number:", 
                font=("Inter", 12), 
                text_color=("gray40", self.TEXT_SECONDARY)
            ).pack(anchor="w")
            
            phone_test = ctk.CTkEntry(
                pop_frame, 
                placeholder_text="e.g., 01719074004", 
                height=40, 
                corner_radius=8,
                fg_color=("white", self.CARD_DARK)
            )
            phone_test.pack(fill="x", pady=(5, 20))
            
            def trigger_test():
                num = phone_test.get().strip()
                if num:
                    import threading
                    if hasattr(self, 'send_absent_sms'):
                        threading.Thread(target=self.send_absent_sms, args=("TEST", "User", num)).start()
                    messagebox.showinfo("Sent", f"✅ Test SMS sent to {num}")
                    test_pop.destroy()
                else:
                    messagebox.showwarning("Warning", "Please enter a phone number")
            
            ctk.CTkButton(
                pop_frame, 
                text="Send Test SMS", 
                command=trigger_test, 
                fg_color="#EC4899", 
                hover_color="#DB2777",
                height=40, 
                corner_radius=8, 
                font=("Inter", 13, "bold")
            ).pack(pady=10)
        
        # Test বাটন
        test_btn = ctk.CTkButton(
            btn_frame, 
            text="📱 Send Test SMS", 
            command=open_test_sms_popup, 
            fg_color="#EC4899", 
            hover_color="#DB2777", 
            height=45, 
            corner_radius=8, 
            font=("Inter", 13, "bold"),
            width=180
        )
        test_btn.pack(side="left")
        
        # ========== ব্যাক টু মেনু বাটন (নতুন যোগ করা) ==========
        back_to_menu_btn = ctk.CTkButton(
            self.settings_content,
            text="← Back to Settings Menu",
            font=("Inter", 14, "bold"),
            fg_color="#6B7280",
            hover_color="#4B5563",
            height=40,
            corner_radius=8,
            command=self.show_settings_menu
        )
        back_to_menu_btn.pack(pady=(10, 0))

    def show_user_settings(self):
        """ইউজার সেটিংস দেখান (আপনার পুরোনো লজিক)"""
        # কন্টেন্ট এরিয়া ক্লিয়ার
        for widget in self.settings_content.winfo_children():
            widget.destroy()
        
        # ব্যাক বাটন দেখান
        self.back_btn.pack(pady=(0, 20))
        
        # ইউজার কার্ড
        user_card = ctk.CTkFrame(self.settings_content, fg_color=("white", self.CARD_DARK), corner_radius=15)
        user_card.pack(fill="x", pady=(0, 20))
        
        # হেডার
        header_frame = ctk.CTkFrame(user_card, fg_color="transparent")
        header_frame.pack(fill="x", padx=20, pady=(15, 10))
        
        ctk.CTkLabel(header_frame, text="🔐 User Access Control", 
                    font=("Inter", 20, "bold"), 
                    text_color=self.ACCENT_BLUE).pack(side="left")
        
        # ফর্ম
        form_frame = ctk.CTkFrame(user_card, fg_color="transparent")
        form_frame.pack(fill="x", padx=20, pady=(0, 20))
        
        # ইউজার সিলেক্ট
        ctk.CTkLabel(form_frame, text="Select User:", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).pack(anchor="w", pady=(5, 2))
        
        user_var = ctk.StringVar(value="admin")
        user_combo = ctk.CTkComboBox(form_frame, values=["admin", "operator"], 
                                    variable=user_var, width=480, height=40,
                                    fg_color=("white", self.CARD_DARK),
                                    button_color=self.ACCENT_BLUE,
                                    dropdown_fg_color=("white", self.CARD_DARK),
                                    corner_radius=8)
        user_combo.pack(fill="x", pady=(0, 15))
        
        # পাসওয়ার্ড ফিল্ড
        ctk.CTkLabel(form_frame, text="Current Password:", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).pack(anchor="w", pady=(5, 2))
        old_p_e = ctk.CTkEntry(form_frame, placeholder_text="••••••••", show="*",
                            height=40, corner_radius=8,
                            fg_color=("white", self.CARD_DARK))
        old_p_e.pack(fill="x", pady=(0, 10))
        
        ctk.CTkLabel(form_frame, text="New Password:", font=("Inter", 12), 
                    text_color=("gray40", self.TEXT_SECONDARY)).pack(anchor="w", pady=(5, 2))
        new_p_e = ctk.CTkEntry(form_frame, placeholder_text="••••••••", show="*",
                            height=40, corner_radius=8,
                            fg_color=("white", self.CARD_DARK))
        new_p_e.pack(fill="x", pady=(0, 15))
        
        def change_password():
            old_p, new_p = old_p_e.get(), new_p_e.get()
            if not old_p or not new_p:
                messagebox.showwarning("Warning", "❌ Please fill both password fields!")
                return
            conn = sqlite3.connect(DB_PATH)
            user_data = conn.execute("SELECT password FROM users WHERE username=?", (user_var.get(),)).fetchone()
            if user_data and user_data[0] == hash_password(old_p):
                conn.execute("UPDATE users SET password=? WHERE username=?", (hash_password(new_p), user_var.get()))
                conn.commit()
                conn.close()
                messagebox.showinfo("Success", "✅ Password Updated Successfully!")
                old_p_e.delete(0, 'end')
                new_p_e.delete(0, 'end')
            else:
                conn.close()
                messagebox.showerror("Error", "❌ Old password incorrect!")
        
        ctk.CTkButton(form_frame, text="Update Password", command=change_password, 
                    fg_color="#F59E0B", hover_color="#D97706",
                    height=40, corner_radius=8, font=("Inter", 13, "bold")).pack(pady=10)

    def show_theme_settings(self):
        """থিম সেটিংস দেখান (আপনার পুরোনো লজিক)"""
        # কন্টেন্ট এরিয়া ক্লিয়ার
        for widget in self.settings_content.winfo_children():
            widget.destroy()
        
        # ব্যাক বাটন দেখান
        self.back_btn.pack(pady=(0, 20))
        
        # থিম কার্ড
        theme_card = ctk.CTkFrame(self.settings_content, fg_color=("white", self.CARD_DARK), corner_radius=15)
        theme_card.pack(fill="x", pady=(0, 20))
        
        # হেডার
        header_frame = ctk.CTkFrame(theme_card, fg_color="transparent")
        header_frame.pack(fill="x", padx=20, pady=(15, 10))
        
        ctk.CTkLabel(header_frame, text="🎨 Appearance Settings", 
                    font=("Inter", 20, "bold"), 
                    text_color=self.ACCENT_BLUE).pack(side="left")
        
        # থিম ফ্রেম
        theme_frame = ctk.CTkFrame(theme_card, fg_color="transparent")
        theme_frame.pack(fill="x", padx=20, pady=(0, 20))
        
        def toggle_theme():
            ctk.set_appearance_mode("dark" if theme_switch.get() == 1 else "light")
        
        theme_switch = ctk.CTkSwitch(theme_frame, text="Enable Dark Mode", 
                                    command=toggle_theme, 
                                    font=("Inter", 14, "bold"),
                                    text_color=("gray20", self.TEXT_PRIMARY),
                                    progress_color=self.ACCENT_BLUE)
        theme_switch.pack(anchor="w", pady=10)
        
        if ctk.get_appearance_mode() == "Dark":
            theme_switch.select()

    def show_data_management(self):
        """Data Management - ফি, খরচ ও অ্যাটেন্ডেন্স ডাটা মুছুন"""
        for widget in self.settings_content.winfo_children():
            widget.destroy()

        self.back_btn.pack(pady=(0, 15))

        # মেইন ফ্রেম
        frame = ctk.CTkFrame(self.settings_content, fg_color=("white", self.CARD_DARK), corner_radius=15)
        frame.pack(fill="both", expand=True, padx=10, pady=10)

        # হেডার
        ctk.CTkLabel(
            frame,
            text="🗑️ Data Management",
            font=("Inter", 20, "bold"),
            text_color="#EF4444"
        ).pack(anchor="w", padx=20, pady=(20, 5))

        ctk.CTkLabel(
            frame,
            text="⚠️ Student records will NOT be affected. Only selected data will be deleted permanently.",
            font=("Inter", 11),
            text_color="#F59E0B",
            wraplength=600,
            justify="left"
        ).pack(anchor="w", padx=20, pady=(0, 15))

        # Divider
        ctk.CTkFrame(frame, height=1, fg_color=("#E5E7EB", "#2D2D2D")).pack(fill="x", padx=20, pady=(0, 15))

        # বাটন কনফিগ
        actions = [
            {
                "icon": "💰",
                "title": "Clear All Fee Records",
                "desc": "finance টেবিল থেকে সব ফি রেকর্ড মুছবে",
                "color": "#3B82F6",
                "table": "finance",
                "confirm_msg": "সব ফি রেকর্ড মুছে ফেলবেন?\n\nএই কাজ পূর্বাবস্থায় ফেরানো যাবে না।"
            },
            {
                "icon": "💸",
                "title": "Clear All Expenses",
                "desc": "other_expenses ও salary_payments মুছবে",
                "color": "#F59E0B",
                "table": "expenses",
                "confirm_msg": "সব খরচের রেকর্ড (other expenses ও salary payments) মুছে ফেলবেন?\n\nএই কাজ পূর্বাবস্থায় ফেরানো যাবে না।"
            },
            {
                "icon": "🏦",
                "title": "Clear All Financial Data",
                "desc": "ফি + সব খরচ একসাথে মুছবে",
                "color": "#EF4444",
                "table": "all_finance",
                "confirm_msg": "সম্পূর্ণ আর্থিক ডাটা (ফি + খরচ) মুছে ফেলবেন?\n\nএই কাজ পূর্বাবস্থায় ফেরানো যাবে না।"
            },
            {
                "icon": "📅",
                "title": "Clear Attendance Records",
                "desc": "student ও teacher উপস্থিতি মুছবে",
                "color": "#8B5CF6",
                "table": "attendance",
                "confirm_msg": "সব উপস্থিতির রেকর্ড মুছে ফেলবেন?\n\nএই কাজ পূর্বাবস্থায় ফেরানো যাবে না।"
            },
        ]

        for action in actions:
            row = ctk.CTkFrame(frame, fg_color=("gray97", "#1E293B"), corner_radius=10)
            row.pack(fill="x", padx=20, pady=5)

            # বাম অংশ - তথ্য
            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", fill="both", expand=True, padx=15, pady=12)

            ctk.CTkLabel(
                left,
                text=f"{action['icon']}  {action['title']}",
                font=("Inter", 13, "bold"),
                text_color=action['color'],
                anchor="w"
            ).pack(anchor="w")

            ctk.CTkLabel(
                left,
                text=action['desc'],
                font=("Inter", 10),
                text_color=("gray50", "gray40"),
                anchor="w"
            ).pack(anchor="w", pady=(2, 0))

            # ডান অংশ - বাটন
            ctk.CTkButton(
                row,
                text="Delete →",
                fg_color=action['color'],
                hover_color=action['color'],
                width=100,
                height=35,
                font=("Inter", 12, "bold"),
                corner_radius=8,
                command=lambda t=action['table'], m=action['confirm_msg'], ttl=action['title']:
                    self.confirm_data_delete(t, m, ttl)
            ).pack(side="right", padx=15, pady=12)

    def confirm_data_delete(self, table, message, title):
        """Double confirmation দিয়ে data delete করুন"""

        # প্রথম confirmation
        if not messagebox.askyesno(
            "⚠️ Confirm Delete",
            f"{message}\n\nআপনি কি নিশ্চিত?",
            icon="warning"
        ):
            return

        # দ্বিতীয় confirmation - extra safety
        if not messagebox.askyesno(
            "⚠️ FINAL WARNING",
            f"'{title}' - এটি চিরতরে মুছে যাবে!\n\nআবার নিশ্চিত করুন - এগিয়ে যাবেন?",
            icon="warning"
        ):
            return

        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            deleted = 0

            if table == "finance":
                cursor.execute("DELETE FROM finance")
                deleted = cursor.rowcount

            elif table == "expenses":
                cursor.execute("DELETE FROM other_expenses")
                d1 = cursor.rowcount
                cursor.execute("DELETE FROM salary_payments")
                d2 = cursor.rowcount
                deleted = d1 + d2

            elif table == "all_finance":
                cursor.execute("DELETE FROM finance")
                d1 = cursor.rowcount
                cursor.execute("DELETE FROM other_expenses")
                d2 = cursor.rowcount
                cursor.execute("DELETE FROM salary_payments")
                d3 = cursor.rowcount
                deleted = d1 + d2 + d3

            elif table == "attendance":
                cursor.execute("DELETE FROM attendance")
                d1 = cursor.rowcount
                cursor.execute("DELETE FROM teacher_attendance")
                d2 = cursor.rowcount
                deleted = d1 + d2

            conn.commit()
            conn.close()

            messagebox.showinfo(
                "✅ Done",
                f"'{title}' সফলভাবে মুছা হয়েছে।\n\nমোট {deleted}টি রেকর্ড মুছা হয়েছে।"
            )

            # Settings মেনুতে ফিরে যাও
            self.show_settings_menu()

        except Exception as e:
            messagebox.showerror("Error", f"Delete failed: {str(e)}")

    def show_developer_info(self):
        """ডেভেলপার ইনফো দেখান (নতুন)"""
        # কন্টেন্ট এরিয়া ক্লিয়ার
        for widget in self.settings_content.winfo_children():
            widget.destroy()
        
        # ব্যাক বাটন দেখান
        self.back_btn.pack(pady=(0, 20))
        
        # ডেভেলপার কার্ড
        dev_card = ctk.CTkFrame(self.settings_content, fg_color=("white", self.CARD_DARK), corner_radius=15)
        dev_card.pack(fill="x", pady=(0, 20))
        
        # হেডার
        header_frame = ctk.CTkFrame(dev_card, fg_color="transparent")
        header_frame.pack(fill="x", padx=20, pady=(15, 10))
        
        ctk.CTkLabel(header_frame, text="👨‍💻 Developer Information", 
                    font=("Inter", 20, "bold"), 
                    text_color=self.ACCENT_BLUE).pack(side="left")
        
        # ডেভেলপার তথ্য
        info_frame = ctk.CTkFrame(dev_card, fg_color=("gray95", "#0D1117"), corner_radius=10)
        info_frame.pack(fill="x", padx=20, pady=(0, 20))
        
        dev_details = [
            ("👤 Developer:", "Md. Hussainuzzaman Hannan"),
            ("📧 Email:", "hannan01719@gmail.com"),
            ("📱 WhatsApp:", "01719074004"),
            ("💻 System:", "Zayaanify ERP v1.0"),
            ("📅 Last Updated:", "2026")
        ]
        
        for label, value in dev_details:
            row = ctk.CTkFrame(info_frame, fg_color="transparent")
            row.pack(fill="x", padx=15, pady=8)
            
            ctk.CTkLabel(row, text=label, font=("Inter", 12, "bold"),
                        text_color=self.ACCENT_BLUE, width=100).pack(side="left")
            
            ctk.CTkLabel(row, text=value, font=("Inter", 12),
                        text_color=("gray20", self.TEXT_PRIMARY)).pack(side="left", padx=(10, 0))
        
        # কপিরাইট
        ctk.CTkLabel(dev_card, text="© 2026 Zayaanify. All rights reserved.", 
                    font=("Inter", 10), 
                    text_color=("gray40", self.TEXT_SECONDARY)).pack(pady=(0, 15))

    # --- ইউটিলিটি ফাংশন ---
    def create_treeview(self, cols, master=None):
        # যদি কোনো নির্দিষ্ট ফ্রেম (যেমন বর্ডার ফ্রেম) দেওয়া না হয়, তবে কন্টেইনার ব্যবহার করবে
        target_master = master if master else self.container
        
        # ১. টেবিলের ফন্ট এবং ডার্ক মোড স্টাইল কনফিগারেশন
        style = ttk.Style()
        current_mode = ctk.get_appearance_mode()
        
        if current_mode == "Dark":
            style.theme_use("default") # ডার্ক মোড কাস্টমাইজেশনের জন্য বেস্ট
            style.configure("Treeview", 
                            background="#161B22", 
                            foreground="#E6EDF3", 
                            fieldbackground="#161B22", 
                            rowheight=35,
                            borderwidth=0,
                            font=("Inter", 12))
            style.configure("Treeview.Heading", 
                            background="#0D1117", 
                            foreground="#58A6FF", 
                            font=("Inter", 13, "bold"),
                            borderwidth=0)
            # সিলেক্টেড রো-এর কালার
            style.map("Treeview", background=[('selected', '#21262D')], foreground=[('selected', '#58A6FF')])
        else:
            # লাইট মোড কনফিগারেশন
            style.theme_use("vista") 
            style.configure("Treeview.Heading", font=("Inter", 13, "bold"))
            style.configure("Treeview", font=("Inter", 12), rowheight=35)

        # ২. টেবিল তৈরি (এখন target_master ব্যবহার করবে)
        self.tree = ttk.Treeview(target_master, columns=cols, show="headings")
        
        for c in cols: 
            self.tree.heading(c, text=c.upper())
            self.tree.column(c, anchor="center", width=160) 
            
        # ৩. প্যাক করা (বর্ডারের সাথে সামঞ্জস্য রেখে প্যাডিং কমানো হয়েছে)
        self.tree.pack(fill="both", expand=True, padx=2, pady=2)

    def refresh_table(self, table):
        # শুধু staff টেবিলের জন্য আলাদা ফাংশন আছে
        if table == "staff":
            self.refresh_staff_table()
            return
        
        for r in self.tree.get_children(): 
            self.tree.delete(r)
        conn = sqlite3.connect(DB_PATH, timeout=5)
        data = conn.execute(f"SELECT * FROM {table}").fetchall()
        conn.close()
        for d in data: 
            self.tree.insert("", "end", values=d)

    def delete_record(self, table, col):
        # ১. অপারেটর চেক
        if self.user_role == "Operator":
            messagebox.showwarning("Access Restricted", "Operator accounts are not authorized to delete records")
            return
        
        # ২. সিলেক্টেড আইটেম চেক (সঠিক Treeview সিলেক্ট করা)
        # স্টাফের জন্য staff_tree এবং স্টুডেন্টের জন্য tree ব্যবহার করা হচ্ছে
        current_tree = self.staff_tree if table == "staff" and hasattr(self, 'staff_tree') else self.tree
        
        try:
            sel = current_tree.selection()
            if not sel:
                messagebox.showwarning("Selection Error", "❌ Please select a record to delete")
                return
            
            # ৩. সিলেক্টেড রো থেকে ID বের করা
            selected_item = sel[0]
            record_id = str(current_tree.item(selected_item)['values'][0]).strip()
            
            if not record_id:
                messagebox.showerror("Error", "Could not identify record ID")
                return
            
            # ৪. কনফার্মেশন
            if not messagebox.askyesno("Confirm Delete", f"Are you sure you want to delete ID: {record_id}?"):
                return
            
            # ৫. ডাটাবেজ থেকে ডিলিট
            import sqlite3
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            
            # ফরেন কি কনস্ট্রেইন্ট থাকলে সেগুলো আগে ডিলিট করা (অপশনাল কিন্তু নিরাপদ)
            if table == "staff":
                cursor.execute("DELETE FROM salary_payments WHERE staff_id=?", (record_id,))
            
            cursor.execute(f"DELETE FROM {table} WHERE {col}=?", (record_id,))
            conn.commit()
            affected = cursor.rowcount
            conn.close()
            
            if affected > 0:
                messagebox.showinfo("Success", f"Record ID {record_id} deleted successfully!")
                
                # ৬. টেবিল রিফ্রেশ
                if table == "students":
                    self.refresh_student_table()
                elif table == "staff":
                    self.refresh_staff_table()
                else:
                    if hasattr(self, 'refresh_table'):
                        self.refresh_table(table)
            else:
                messagebox.showwarning("Warning", f"Record ID {record_id} not found in database!")
                if table == "staff": self.refresh_staff_table()
                
        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete: {str(e)}")

    def add_popup(self, table, cols):
        """Add new staff with all fields"""
        pop = ctk.CTkToplevel(self)
        pop.geometry("450x600")
        pop.attributes("-topmost", True)
        pop.resizable(True, True)
        pop.title(f"Add New {table.capitalize()}")
        
        # Center window
        pop.update_idletasks()
        x = (pop.winfo_screenwidth() // 2) - (450 // 2)
        y = (pop.winfo_screenheight() // 2) - (600 // 2)
        pop.geometry(f"+{x}+{y}")
        
        # Header
        header_frame = ctk.CTkFrame(pop, fg_color="#3B82F6", height=40, corner_radius=0)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)
        
        ctk.CTkLabel(
            header_frame,
            text="➕ Add New Staff",
            font=("Inter", 18, "bold"),
            text_color="white"
        ).pack(pady=8)
        
        # Main content
        main_frame = ctk.CTkFrame(pop, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=25, pady=15)
        
        # Scrollable frame
        scroll_frame = ctk.CTkScrollableFrame(main_frame, fg_color="transparent", height=450)
        scroll_frame.pack(fill="both", expand=True)
        
        fields = [
            ("ID *", "id"),
            ("Name *", "name"),
            ("Role *", "role"),
            ("Salary", "salary"),
            ("Subject", "subject"),
            ("Phone", "phone"),
            ("Salary Type", "salary_type"),
            ("Per Class Rate", "per_class_rate")
        ]
        
        entries = {}
        
        for label, field in fields:
            field_frame = ctk.CTkFrame(scroll_frame, fg_color="transparent")
            field_frame.pack(fill="x", pady=5)
            
            ctk.CTkLabel(
                field_frame,
                text=label,
                font=("Inter", 12, "bold"),
                text_color=("gray20", "gray70"),
                width=100,
                anchor="w"
            ).pack(side="left", padx=(0, 10))
            
            if field == "salary_type":
                # Combo box for salary type
                salary_types = ["Monthly", "Per Class", "Contractual", "Hourly"]
                entry = ctk.CTkComboBox(
                    field_frame,
                    values=salary_types,
                    width=250,
                    height=35,
                    font=("Inter", 12),
                    dropdown_font=("Inter", 12),
                    fg_color=("white", "#2D2D2D"),
                    border_color=("#E5E7EB", "#404040"),
                    button_color="#3B82F6",
                    button_hover_color="#2563EB"
                )
                entry.pack(side="left", fill="x", expand=True)
                entry.set("Monthly")
                entries[field] = entry
                
            elif field == "per_class_rate":
                entry = ctk.CTkEntry(
                    field_frame,
                    width=250,
                    height=35,
                    font=("Inter", 12),
                    fg_color=("white", "#2D2D2D"),
                    border_color=("#E5E7EB", "#404040")
                )
                entry.pack(side="left", fill="x", expand=True)
                entry.insert(0, "0")
                entries[field] = entry
                
            else:
                entry = ctk.CTkEntry(
                    field_frame,
                    width=250,
                    height=35,
                    font=("Inter", 12),
                    fg_color=("white", "#2D2D2D"),
                    border_color=("#E5E7EB", "#404040")
                )
                entry.pack(side="left", fill="x", expand=True)
                entries[field] = entry
        
        def save():
            # Get values
            id_val = entries["id"].get().strip()
            name = entries["name"].get().strip()
            role = entries["role"].get().strip()
            salary = entries["salary"].get().strip()
            subject = entries["subject"].get().strip()
            phone = entries["phone"].get().strip()
            salary_type = entries["salary_type"].get()
            per_class_rate = entries["per_class_rate"].get().strip()
            
            # Validation
            if not id_val or not name or not role:
                messagebox.showwarning("Warning", "ID, Name and Role are required fields!")
                return
            
            try:
                salary_float = float(salary) if salary else 0
                per_class_rate_float = float(per_class_rate) if per_class_rate else 0
            except ValueError:
                messagebox.showwarning("Warning", "Please enter valid numbers for salary fields!")
                return
            
            # Check duplicate ID
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM staff WHERE id=?", (id_val,))
            if cursor.fetchone():
                conn.close()
                messagebox.showerror("Error", f"Staff ID {id_val} already exists!")
                return
            
            try:
                cursor.execute("""
                    INSERT INTO staff 
                    (id, name, role, salary, subject, phone, salary_type, per_class_rate) 
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (id_val, name, role, salary_float, subject, phone, salary_type, per_class_rate_float))
                
                conn.commit()
                conn.close()
                
                pop.destroy()
                self.refresh_staff_table()
                messagebox.showinfo("Success", f"✅ Staff {name} added successfully!")
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save: {str(e)}")
        
        # Button frame
        button_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        button_frame.pack(fill="x", pady=(15, 5))
        
        ctk.CTkButton(
            button_frame,
            text="💾 Save Staff",
            command=save,
            fg_color="#10B981",
            hover_color="#059669",
            height=40,
            font=("Inter", 13, "bold"),
            corner_radius=8
        ).pack(side="left", padx=(0, 10), fill="x", expand=True)
        
        ctk.CTkButton(
            button_frame,
            text="✖ Cancel",
            command=pop.destroy,
            fg_color="#EF4444",
            hover_color="#DC2626",
            height=40,
            font=("Inter", 13, "bold"),
            corner_radius=8
        ).pack(side="right", fill="x", expand=True)
        
    # --- ব্যাকআপ সেকশন ---
    def backup_database(self):
        if hasattr(self, 'user_role') and self.user_role == "Operator":
            messagebox.showwarning("Access Denied", "Admins only")
            return

        import shutil, os
        from tkinter import filedialog
        from datetime import date
        
        source = DB_PATH # অথবা আপনার ডাটাবেজের নাম
        if not os.path.exists(source):
            messagebox.showerror("Error", "❌ Database file not found!")
            return
            
        default_name = f"Zayaanify_Backup_{date.today().strftime('%Y-%m-%d')}.db"
        destination = filedialog.asksaveasfilename(defaultextension=".db", 
                                                 initialfile=default_name,
                                                 title="Where do you want to save the backup?")
        
        if destination:
            try:
                shutil.copy2(source, destination)
                messagebox.showinfo("Success", f"✅ Backup created successfully:\n{destination}")
            except Exception as e:
                messagebox.showerror("Error", f"⛔ Error creating backup: {str(e)}")
                
    # --- গ্রেডিং লজিক ---
    def calculate_grade(self, marks):
        if marks >= 80: return "A+", 5.0
        elif marks >= 70: return "A", 4.0
        elif marks >= 60: return "A-", 3.5
        elif marks >= 50: return "B", 3.0
        elif marks >= 40: return "C", 2.0
        elif marks >= 33: return "D", 1.0
        else: return "F", 0.0

    def add_marks_popup(self):
        """পরীক্ষার নম্বর ইনপুট ফর্ম - গ্রিড লেআউট ফিক্সড ভার্সন"""
        pop = ctk.CTkToplevel(self)
        pop.title("📝 Add Exam Marks")
        pop.geometry("1000x730")
        pop.resizable(True, True)
        
        # সেন্টার পজিশন
        pop.update_idletasks()
        x = (pop.winfo_screenwidth() // 2) - (1000 // 2)
        y = (pop.winfo_screenheight() // 2) - (730 // 2)
        pop.geometry(f"+{x}+{y}")
        
        pop.grab_set()
        pop.focus_set()

        # উইন্ডোটিকে গ্রিড কনফিগার করা (যাতে ট্যাবভিউ বড় হয় কিন্তু বাটন নিচে থাকে)
        pop.grid_rowconfigure(0, weight=1) # ট্যাবভিউ এর জন্য
        pop.grid_rowconfigure(1, weight=0) # বাটনের জন্য (ফিক্সড)
        pop.grid_rowconfigure(2, weight=0) # ফুটারের জন্য (ফিক্সড)
        pop.grid_columnconfigure(0, weight=1)

        # ========== ১. ট্যাব ভিউ সেকশন ==========
        tabview = ctk.CTkTabview(pop) 
        tabview.grid(row=0, column=0, padx=20, pady=(20, 5), sticky="nsew")
        
        # ট্যাবগুলো তৈরি করা
        tab1 = tabview.add("📚 Subject Wise")
        self.create_subject_wise_tab(tab1, pop)
        
        tab2 = tabview.add("👤 Student Wise")
        self.create_student_wise_tab(tab2, pop)

        # ========== ২. বাটন এরিয়া সেকশন ==========
        btn_container = ctk.CTkFrame(pop, fg_color="transparent")
        btn_container.grid(row=1, column=0, padx=30, pady=15, sticky="ew")

        # বাম পাশের বাটনগুলো
        left_btns = ctk.CTkFrame(btn_container, fg_color="transparent")
        left_btns.pack(side="left")

        # Save বাটন - বর্তমানে কোন ট্যাব সক্রিয় তার উপর ভিত্তি করে সেভ করবে
        save_btn = ctk.CTkButton(
            left_btns, 
            text="💾 Save All Marks",
            command=lambda: self.save_marks_based_on_tab(tabview, pop),
            fg_color="#2ecc71", 
            hover_color="#27ae60", 
            width=150, 
            height=40, 
            font=("Inter", 13, "bold")
        )
        save_btn.pack(side="left", padx=5)

        # Refresh বাটন - বর্তমান ট্যাব রিফ্রেশ করবে
        refresh_btn = ctk.CTkButton(
            left_btns, 
            text="🔄 Refresh",
            command=lambda: self.refresh_based_on_tab(tabview),
            fg_color="#3498db", 
            hover_color="#2980b9", 
            width=100, 
            height=40
        )
        refresh_btn.pack(side="left", padx=5)

        # Clear All বাটন - বর্তমান ট্যাবের ফর্ম ক্লিয়ার করবে
        clear_btn = ctk.CTkButton(
            left_btns, 
            text="🗑️ Clear All",
            command=lambda: self.clear_based_on_tab(tabview),
            fg_color="#e67e22", 
            hover_color="#d35400", 
            width=100, 
            height=40
        )
        clear_btn.pack(side="left", padx=5)

        # ডান পাশের বাটনগুলো
        right_btns = ctk.CTkFrame(btn_container, fg_color="transparent")
        right_btns.pack(side="right")

        # Preview বাটন - বর্তমান ট্যাবের প্রিভিউ দেখাবে
        preview_btn = ctk.CTkButton(
            right_btns, 
            text="👁️ Preview",
            command=lambda: self.preview_based_on_tab(tabview, pop),
            fg_color="#9b59b6", 
            hover_color="#8e44ad", 
            width=100, 
            height=40
        )
        preview_btn.pack(side="left", padx=5)

        # Cancel বাটন
        cancel_btn = ctk.CTkButton(
            right_btns, 
            text="✖ Cancel",
            command=pop.destroy,
            fg_color="#e74c3c", 
            hover_color="#c0392b", 
            width=100, 
            height=40
        )
        cancel_btn.pack(side="left", padx=5)
        
        # ========== ৩. ফুটার সেকশন ==========
        footer_frame = ctk.CTkFrame(pop, fg_color=("gray95", "gray20"), height=30)
        footer_frame.grid(row=2, column=0, sticky="ew")
        footer_frame.pack_propagate(False)
        
        ctk.CTkLabel(
            footer_frame,
            text="Subject Wise: এক সাবজেক্টের জন্য সব স্টুডেন্টের মার্কস | Student Wise: এক স্টুডেন্টের সব সাবজেক্টের মার্কস",
            font=("Inter", 10),
            text_color=("gray50", "gray40")
        ).pack(pady=5)
        
        
    # ========== এখানে হেল্পার মেথডগুলো যোগ করুন ==========
    def save_marks_based_on_tab(self, tabview, popup):
        """কোন ট্যাব সক্রিয় তার উপর ভিত্তি করে মার্কস সেভ করে"""
        current_tab = tabview.get()
        print(f"Current tab: {current_tab}")  # ডিবাগ করার জন্য
            
        if current_tab == "📚 Subject Wise":
            print("Calling save_subject_wise_marks()")
            self.save_subject_wise_marks()
        else:  # Student Wise
            print("Calling save_student_all_subjects()")
            self.save_student_all_subjects()
    
    def refresh_based_on_tab(self, tabview):
        """কোন ট্যাব সক্রিয় তার উপর ভিত্তি করে রিফ্রেশ করে"""
        current_tab = tabview.get()
        
        if current_tab == "📚 Subject Wise":
            if hasattr(self, 'refresh_subject_wise'):
                self.refresh_subject_wise()
            else:
                messagebox.showinfo("Info", "Refresh Subject Wise")
        else:  # Student Wise
            if hasattr(self, 'refresh_student_marks'):
                self.refresh_student_marks()
            else:
                messagebox.showinfo("Info", "Refresh Student Wise")
    
    def clear_based_on_tab(self, tabview):
        """কোন ট্যাব সক্রিয় তার উপর ভিত্তি করে ফর্ম ক্লিয়ার করে"""
        current_tab = tabview.get()
        
        if current_tab == "📚 Subject Wise":
            if hasattr(self, 'clear_subject_wise_form'):
                self.clear_subject_wise_form()
            else:
                messagebox.showinfo("Info", "Clear Subject Wise")
        else:  # Student Wise
            if hasattr(self, 'clear_subject_entries'):
                self.clear_subject_entries()
            else:
                messagebox.showinfo("Info", "Clear Student Wise")
    
    def preview_based_on_tab(self, tabview, popup):
        """কোন ট্যাব সক্রিয় তার উপর ভিত্তি করে প্রিভিউ দেখায়"""
        current_tab = tabview.get()
        
        if current_tab == "📚 Subject Wise":
            # Subject Wise Preview - সঠিক মেথড কল করুন
            if hasattr(self, 'preview_subject_marksheet'):
                self.preview_subject_marksheet(popup)
            elif hasattr(self, 'preview_marksheet'):
                self.preview_marksheet(popup)
            else:
                messagebox.showinfo("Preview", "Subject Wise Preview")
        else:  # Student Wise
            # Student Wise Preview - সঠিক মেথড কল করুন
            if hasattr(self, 'preview_student_marksheet'):
                self.preview_student_marksheet(popup)
            elif hasattr(self, 'preview_marksheet'):
                self.preview_marksheet(popup)
            else:
                messagebox.showinfo("Preview", "Student Wise Preview")


    def create_subject_wise_tab(self, parent, popup_window):
        """📚 Subject Wise Tab - চারটি বক্স এক লাইনে"""
        
        # ========== পরীক্ষার তথ্য সেকশন ==========
        exam_section = ctk.CTkFrame(parent, fg_color=("white", "#161B22"), corner_radius=12)
        exam_section.pack(fill="x", pady=(10, 15), padx=10)
        
        ctk.CTkLabel(
            exam_section,
            text="📋 Exam Information",
            font=("Inter", 16, "bold"),
            text_color=("gray20", "gray70")
        ).pack(anchor="w", padx=15, pady=(12, 5))
        
        # 🔥 চার কলামের গ্রিড - সবগুলো এক লাইনে
        exam_grid = ctk.CTkFrame(exam_section, fg_color="transparent")
        exam_grid.pack(fill="x", padx=15, pady=(0, 15))
        
        # গ্রিড কনফিগার - ৪টি কলাম সমান ওয়িড্থে
        for i in range(4):
            exam_grid.columnconfigure(i, weight=1)
        
        # 1. ক্লাস সিলেক্টর (কলাম 0)
        ctk.CTkLabel(
            exam_grid,
            text="📚 Select Class",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=0, padx=(0, 5), pady=(0, 2), sticky="w")
        
        class_options = ["Class 3", "Class 4", "Class 5", "Class 6", 
                        "Class 7", "Class 8", "Class 9", "Class 10"]
        self.class_var = ctk.StringVar(value="Select Class")
        self.class_dropdown = ctk.CTkComboBox(
            exam_grid,
            values=class_options,
            variable=self.class_var,
            height=38,
            font=("Inter", 12),
            dropdown_font=("Inter", 12),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color="#3B82F6",
            button_hover_color="#2563EB",
            command=self.load_students_by_class,
            state="normal"
        )
        self.class_dropdown.grid(row=1, column=0, padx=(0, 5), pady=(0, 0), sticky="ew")
        
        # 2. পরীক্ষার ধরন (কলাম 1)
        ctk.CTkLabel(
            exam_grid,
            text="📌 Exam Type",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=1, padx=5, pady=(0, 2), sticky="w")
        
        exam_types = ["Weekly Test", "Monthly Exam", "1st Semester", "2nd Semester", "Final Exam", "Model Test"]
        self.exam_type_var = ctk.StringVar(value="Select Exam Type")
        self.exam_type_dropdown = ctk.CTkComboBox(
            exam_grid,
            values=exam_types,
            variable=self.exam_type_var,
            height=38,
            font=("Inter", 12),
            dropdown_font=("Inter", 12),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color="#3B82F6",
            button_hover_color="#2563EB",
            state="normal"
        )
        self.exam_type_dropdown.grid(row=1, column=1, padx=5, pady=(0, 0), sticky="ew")
        
        # 3. পরীক্ষার বিস্তারিত (কলাম 2)
        ctk.CTkLabel(
            exam_grid,
            text="📅 Exam Detail",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=2, padx=5, pady=(0, 2), sticky="w")
        
        self.exam_detail_entry = ctk.CTkEntry(
            exam_grid,
            placeholder_text="e.g., W1, W2, Feb, Jun",
            height=38,
            font=("Inter", 12),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        self.exam_detail_entry.grid(row=1, column=2, padx=5, pady=(0, 0), sticky="ew")
        
        # 4. পরীক্ষার তারিখ (কলাম 3)
        ctk.CTkLabel(
            exam_grid,
            text="📅 Exam Date",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=3, padx=(5, 0), pady=(0, 2), sticky="w")
        
        # ক্যালেন্ডার উইজেট
        from tkcalendar import DateEntry
        self.subject_wise_exam_date = DateEntry(
            exam_grid, 
            width=12, 
            background='darkblue',
            foreground='white', 
            borderwidth=2, 
            year=2026,
            date_pattern='yyyy-mm-dd'
        )
        self.subject_wise_exam_date.grid(row=1, column=3, padx=(5, 0), pady=(0, 0), sticky="ew")
        
        # ========== বিষয় ও পূর্ণমান সেকশন ==========
        subject_section = ctk.CTkFrame(parent, fg_color=("white", "#161B22"), corner_radius=12)
        subject_section.pack(fill="x", pady=(0, 15), padx=10)
        
        subject_grid = ctk.CTkFrame(subject_section, fg_color="transparent")
        subject_grid.pack(fill="x", padx=15, pady=(12, 15))
        
        # বিষয়ের নাম
        ctk.CTkLabel(
            subject_grid,
            text="📚 Subject",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=0, padx=(0, 10), sticky="w")
        
        subjects = ["Bangla", "English", "Math", "Science", "Religion", "ICT", 
                    "Bangladesh & Global Studies", "Physics", "Chemistry", "Biology", "Higher Math"]
        self.subject_var = ctk.StringVar(value="Select Subject")
        self.subject_dropdown = ctk.CTkComboBox(
            subject_grid,
            values=subjects,
            variable=self.subject_var,
            width=250,
            height=38,
            font=("Inter", 12),
            dropdown_font=("Inter", 12),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color="#3B82F6",
            button_hover_color="#2563EB",
            state="normal"
        )
        self.subject_dropdown.grid(row=0, column=1, padx=(0, 20), sticky="w")
        
        # পূর্ণমান
        ctk.CTkLabel(
            subject_grid,
            text="🔢 Total Marks",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=2, padx=(0, 10), sticky="w")
        
        self.total_marks_entry = ctk.CTkEntry(
            subject_grid,
            placeholder_text="100",
            width=100,
            height=38,
            font=("Inter", 12),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        self.total_marks_entry.grid(row=0, column=3, sticky="w")
        
        # ========== স্টুডেন্ট লিস্ট টেবিল ==========
        student_section = ctk.CTkFrame(parent, fg_color=("white", "#161B22"), corner_radius=12)
        student_section.pack(fill="both", expand=True, pady=(0, 15), padx=10)
        
        ctk.CTkLabel(
            student_section,
            text="👥 Student List",
            font=("Inter", 16, "bold"),
            text_color=("gray20", "gray70")
        ).pack(anchor="w", padx=15, pady=(12, 5))
        
        # টেবিল হেডার
        header_frame = ctk.CTkFrame(student_section, fg_color="transparent")
        header_frame.pack(fill="x", padx=15, pady=(0, 5))
        
        headers = ["SL", "ID", "Student Name", "Marks Obtained", "Grade"]
        col_widths = [40, 80, 200, 120, 80]
        
        for i, (header, width) in enumerate(zip(headers, col_widths)):
            ctk.CTkLabel(
                header_frame,
                text=header,
                font=("Inter", 12, "bold"),
                text_color=("gray30", "gray60"),
                width=width
            ).grid(row=0, column=i, padx=2, sticky="w")
        
        # স্টুডেন্ট কন্টেইনার (স্ক্রলযোগ্য)
        self.students_container = ctk.CTkScrollableFrame(student_section, fg_color="transparent", height=200)
        self.students_container.pack(fill="both", expand=True, padx=15, pady=(0, 15))
        
        # স্টুডেন্ট এন্ট্রি স্টোর করার জন্য
        self.student_entries = []
        
        # ========== প্রিভিউ ফ্রেম ==========
        preview_frame = ctk.CTkFrame(parent, fg_color=("white", "#161B22"), corner_radius=12)
        preview_frame.pack(fill="x", pady=(0, 15), padx=10)
        
        preview_header = ctk.CTkFrame(preview_frame, fg_color="transparent")
        preview_header.pack(fill="x", padx=15, pady=(10, 5))
        
        ctk.CTkLabel(
            preview_header,
            text="🔍 Preview Marksheet",
            font=("Inter", 16, "bold"),
            text_color=("gray20", "gray70")
        ).pack(side="left")
        
        # প্রিভিউ বাটন
        preview_btn = ctk.CTkButton(
            preview_header,
            text="👁️ Preview",
            command=lambda: self.preview_marksheet(popup_window),
            width=100,
            height=32,
            font=("Inter", 12, "bold"),
            fg_color="#8B5CF6",
            hover_color="#7C3AED",
            corner_radius=6
        )
        preview_btn.pack(side="right")
        
        # প্রিভিউ কন্টেন্ট
        self.preview_content = ctk.CTkLabel(
            preview_frame,
            text="Click 'Preview' to see marksheet summary",
            font=("Inter", 11, "italic"),
            text_color=("gray50", "gray40"),
            anchor="w",
            justify="left"
        )
        self.preview_content.pack(fill="x", padx=15, pady=(0, 15))
        
        # ========== বাটন সেকশন ==========
        button_frame = ctk.CTkFrame(parent, fg_color="transparent")
        button_frame.pack(fill="x", pady=(5, 10), padx=10)
        
        # Save All Marks বাটন
        save_btn = ctk.CTkButton(
            button_frame,
            text="💾 Save All Marks",
            command=self.save_subject_wise_marks,  # ✅ সঠিক মেথড
            width=160,
            height=40,
            font=("Inter", 13, "bold"),
            fg_color="#10B981",
            hover_color="#059669",
            corner_radius=6
        )
        save_btn.pack(side="left", padx=(0, 8))
        
        # Refresh বাটন
        refresh_btn = ctk.CTkButton(
            button_frame,
            text="🔄 Refresh",
            command=self.refresh_subject_wise,  # ✅ নতুন মেথড যোগ করতে হবে
            width=100,
            height=40,
            font=("Inter", 12, "bold"),
            fg_color="#3B82F6",
            hover_color="#2563EB",
            corner_radius=6
        )
        refresh_btn.pack(side="left", padx=(0, 8))
        
        def clear_form():
            self.class_var.set("Select Class")
            self.exam_type_var.set("Select Exam Type")
            self.exam_detail_entry.delete(0, 'end')
            from datetime import datetime
            # Exam Date ক্লিয়ার এবং টুডে সেট
            self.subject_wise_exam_date.delete(0, 'end')
            self.subject_wise_exam_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
            self.subject_var.set("Select Subject")
            self.total_marks_entry.delete(0, 'end')
            self.clear_student_list()
            self.preview_content.configure(text="Click 'Preview' to see marksheet summary")
        
        # Clear All বাটন
        clear_btn = ctk.CTkButton(
            button_frame,
            text="🗑️ Clear All",
            command=self.clear_subject_wise_form,  # ✅ নতুন মেথড যোগ করতে হবে
            width=100,
            height=40,
            font=("Inter", 12, "bold"),
            fg_color="#F59E0B",
            hover_color="#D97706",
            corner_radius=6
        )
        clear_btn.pack(side="left", padx=(0, 8))
        
        # Preview বাটন
        preview_btn = ctk.CTkButton(
            button_frame,
            text="👁️ Preview",
            command=lambda: self.preview_subject_marksheet(popup_window),  # ✅ নতুন মেথড
            width=100,
            height=40,
            font=("Inter", 12, "bold"),
            fg_color="#8B5CF6",
            hover_color="#7C3AED",
            corner_radius=6
        )
        preview_btn.pack(side="left", padx=(0, 8))

        # Cancel বাটন
        cancel_btn = ctk.CTkButton(
            button_frame,
            text="✖ Cancel",
            command=popup_window.destroy,
            width=100,
            height=40,
            font=("Inter", 12, "bold"),
            fg_color="#EF4444",
            hover_color="#DC2626",
            corner_radius=6
        )
        cancel_btn.pack(side="right")
        
    def refresh_subject_wise(self):
        """Subject Wise Tab রিফ্রেশ করুন"""
        selected_class = self.class_var.get()
        if selected_class != "Select Class":
            # স্টুডেন্ট লিস্ট রিলোড
            self.load_students_by_class(selected_class)
            messagebox.showinfo("Success", "Student list refreshed!")
        else:
            messagebox.showwarning("Warning", "Please select a class first!")
            
    def clear_subject_wise_form(self):
        """Subject Wise Tab-এর সব ফর্ম ক্লিয়ার করুন"""
        self.class_var.set("Select Class")
        self.exam_type_var.set("Select Exam Type")
        self.exam_detail_entry.delete(0, 'end')
        
        # Exam Date টুডে সেট করুন
        from datetime import datetime
        self.subject_wise_exam_date.delete(0, 'end')
        self.subject_wise_exam_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
        
        self.subject_var.set("Select Subject")
        self.total_marks_entry.delete(0, 'end')
        self.clear_student_list()
        self.preview_content.configure(text="Click 'Preview' to see marksheet summary")
        
        messagebox.showinfo("Success", "Form cleared successfully!")

    def preview_subject_marksheet(self, popup_window):
        """Subject Wise Tab-এর জন্য মার্কশিট প্রিভিউ"""
        # ভ্যালিডেশন
        if self.class_var.get() == "Select Class":
            messagebox.showwarning("Preview Error", "Please select a class!")
            return
        
        if self.exam_type_var.get() == "Select Exam Type":
            messagebox.showwarning("Preview Error", "Please select an exam type!")
            return
        
        if not self.exam_detail_entry.get():
            messagebox.showwarning("Preview Error", "Please enter exam detail!")
            return
        
        if self.subject_var.get() == "Select Subject":
            messagebox.showwarning("Preview Error", "Please select a subject!")
            return
        
        if not self.total_marks_entry.get():
            messagebox.showwarning("Preview Error", "Please enter total marks!")
            return
        
        if not self.student_entries:
            messagebox.showwarning("Preview Error", "No students loaded!")
            return
        
        # পরীক্ষার তথ্য
        exam_type = self.exam_type_var.get()
        exam_detail = self.exam_detail_entry.get()
        exam_date = self.subject_wise_exam_date.get() if hasattr(self, 'subject_wise_exam_date') else ""
        subject = self.subject_var.get()
        total_marks = self.total_marks_entry.get()
        selected_class = self.class_var.get()
        
        # পরীক্ষার নাম ফরম্যাট
        if exam_date:
            exam_name = f"{exam_type} ({exam_detail}) - {exam_date}"
        else:
            exam_name = f"{exam_type} ({exam_detail})"
        
        # প্রিভিউ উইন্ডো - সাইজ বাড়ানো হলো
        preview = ctk.CTkToplevel(popup_window)
        preview.title("📄 Subject Wise Marksheet Preview")
        preview.geometry("700x600")
        preview.transient(popup_window)
        preview.grab_set()
        
        # সেন্টার পজিশন
        preview.update_idletasks()
        x = (preview.winfo_screenwidth() // 2) - (700 // 2)
        y = (preview.winfo_screenheight() // 2) - (600 // 2)
        preview.geometry(f"+{x}+{y}")
        
        # হেডার - হাইট কমানো হলো
        header_frame = ctk.CTkFrame(preview, fg_color="#1E40AF", height=60, corner_radius=0)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)
        
        ctk.CTkLabel(
            header_frame,
            text="Subject Wise Marksheet Preview",
            font=("Inter", 20, "bold"),
            text_color="white"
        ).pack(pady=12)
        
        # পরীক্ষার তথ্য ফ্রেম - প্যাডিং কমানো হলো
        info_frame = ctk.CTkFrame(preview, fg_color=("#EFF6FF", "#1E293B"), corner_radius=8)
        info_frame.pack(fill="x", padx=20, pady=8)
        
        # তথ্য এক লাইনে দেখানোর জন্য ফরম্যাট করা হলো
        info_text = f"📚 Class: {selected_class}    📝 Exam: {exam_name}    📖 Subject: {subject}    🔢 Total: {total_marks}"
        
        ctk.CTkLabel(
            info_frame,
            text=info_text,
            font=("Inter", 12),
            text_color=("#1E293B", "#F8FAFC"),
            justify="left"
        ).pack(pady=8, padx=8)
        
        # টেবিল ফ্রেম
        table_container = ctk.CTkFrame(preview, fg_color=("white", "#0F172A"), corner_radius=8)
        table_container.pack(fill="both", expand=True, padx=20, pady=8)
        
        # টেবিল হেডার
        header_frame2 = ctk.CTkFrame(table_container, fg_color="transparent")
        header_frame2.pack(fill="x", padx=8, pady=(6, 3))
        
        headers = ["SL", "Student ID", "Student Name", "Marks", "Grade"]
        col_widths = [40, 100, 200, 80, 80]
        
        for i, (header, width) in enumerate(zip(headers, col_widths)):
            ctk.CTkLabel(
                header_frame2,
                text=header,
                font=("Inter", 11, "bold"),
                text_color=("#1E40AF", "#60A5FA"),
                width=width
            ).grid(row=0, column=i, padx=1, sticky="w")
        
        # স্ক্রলযোগ্য ফ্রেম - হাইট কমানো হলো
        scroll_frame = ctk.CTkScrollableFrame(table_container, fg_color="transparent", height=280)
        scroll_frame.pack(fill="both", expand=True, padx=8, pady=3)
        
        # স্টুডেন্ট ডাটা দেখানো
        total_marks_sum = 0
        students_with_marks = 0
        
        for idx, entry in enumerate(self.student_entries, 1):
            student_id = entry['student_id']
            student_name = entry['student_name']
            marks = entry['marks_entry'].get()
            grade = entry['grade_label'].cget("text")
            
            row_frame = ctk.CTkFrame(scroll_frame, fg_color="transparent")
            row_frame.pack(fill="x", pady=1)
            
            # SL
            ctk.CTkLabel(
                row_frame,
                text=str(idx),
                font=("Inter", 10),
                text_color=("#334155", "#E2E8F0"),
                width=40,
                anchor="w"
            ).grid(row=0, column=0, padx=1, sticky="w")
            
            # Student ID
            ctk.CTkLabel(
                row_frame,
                text=student_id,
                font=("Inter", 10),
                text_color=("#334155", "#E2E8F0"),
                width=100,
                anchor="w"
            ).grid(row=0, column=1, padx=1, sticky="w")
            
            # Student Name
            ctk.CTkLabel(
                row_frame,
                text=student_name,
                font=("Inter", 10),
                text_color=("#334155", "#E2E8F0"),
                width=200,
                anchor="w"
            ).grid(row=0, column=2, padx=1, sticky="w")
            
            # Marks
            if marks:
                if grade == "F":
                    marks_color = "#DC2626"
                else:
                    marks_color = "#059669"
                
                ctk.CTkLabel(
                    row_frame,
                    text=marks,
                    font=("Inter", 10, "bold"),
                    text_color=marks_color,
                    width=80,
                    anchor="w"
                ).grid(row=0, column=3, padx=1, sticky="w")
                
                try:
                    total_marks_sum += float(marks)
                    students_with_marks += 1
                except:
                    pass
            else:
                ctk.CTkLabel(
                    row_frame,
                    text="-",
                    font=("Inter", 10, "italic"),
                    text_color=("#94A3B8", "#64748B"),
                    width=80,
                    anchor="w"
                ).grid(row=0, column=3, padx=1, sticky="w")
            
            # Grade
            if grade:
                if grade == "F":
                    grade_color = "#DC2626"
                else:
                    grade_color = "#059669"
                    
                ctk.CTkLabel(
                    row_frame,
                    text=grade,
                    font=("Inter", 10, "bold"),
                    text_color=grade_color,
                    width=80,
                    anchor="w"
                ).grid(row=0, column=4, padx=1, sticky="w")
            else:
                ctk.CTkLabel(
                    row_frame,
                    text="-",
                    font=("Inter", 10, "italic"),
                    text_color=("#94A3B8", "#64748B"),
                    width=80,
                    anchor="w"
                ).grid(row=0, column=4, padx=1, sticky="w")
        
        # সামারি ফ্রেম - প্যাডিং কমানো হলো
        summary_frame = ctk.CTkFrame(preview, fg_color=("#EFF6FF", "#1E293B"), corner_radius=8)
        summary_frame.pack(fill="x", padx=20, pady=8)
        
        total_students = len(self.student_entries)
        avg_marks = total_marks_sum / students_with_marks if students_with_marks > 0 else 0
        
        # সামারি এক লাইনে দেখানো হলো
        summary_text = f"Total Students: {total_students} | Marks Entered: {students_with_marks} | Average: {avg_marks:.1f} | Total Sum: {total_marks_sum:.1f}"
        
        ctk.CTkLabel(
            summary_frame,
            text=summary_text,
            font=("Inter", 11, "bold"),
            text_color=("#1E40AF", "#93C5FD"),
        ).pack(pady=8)
        
        # ✅ স্পেসার
        ctk.CTkFrame(preview, fg_color="transparent", height=5).pack(fill="x")
        
        # ✅ বাটনের জন্য আলাদা ফ্রেম - হাইট কমানো হলো
        bottom_frame = ctk.CTkFrame(preview, fg_color="transparent", height=50)
        bottom_frame.pack(fill="x", side="bottom", pady=5)
        bottom_frame.pack_propagate(False)
        
        # ✅ বাটন - সাইজ কমানো হলো
        ctk.CTkButton(
            bottom_frame,
            text="✖ Close Preview",
            command=preview.destroy,
            width=140,
            height=36,
            fg_color="#EF4444",
            hover_color="#DC2626",
            corner_radius=8,
            font=("Inter", 12, "bold")
        ).pack(expand=True)

    def create_student_wise_tab(self, parent, popup_window):
        """👤 Student Wise Tab - অপ্টিমাইজড লেআউট (৫টি ফিল্ড কম্প্যাক্ট)"""
        
        # ========== পরীক্ষার তথ্য সেকশন ==========
        exam_section = ctk.CTkFrame(parent, fg_color=("white", "#161B22"), corner_radius=12)
        exam_section.pack(fill="x", pady=(10, 15), padx=10)
        
        ctk.CTkLabel(
            exam_section,
            text="📋 Exam Information",
            font=("Inter", 16, "bold"),
            text_color=("gray20", "gray70")
        ).pack(anchor="w", padx=15, pady=(12, 5))
        
        # 🔥 ৫টি ফিল্ডের জন্য ৩+২ লেআউট
        # প্রথম সারি: Class, Student, Exam Type
        # দ্বিতীয় সারি: Exam Detail, Exam Date
        
        main_grid = ctk.CTkFrame(exam_section, fg_color="transparent")
        main_grid.pack(fill="x", padx=15, pady=(0, 15))
        
        # প্রথম সারির জন্য ৩টি কলাম
        row1_grid = ctk.CTkFrame(main_grid, fg_color="transparent")
        row1_grid.pack(fill="x", pady=(0, 10))
        
        for i in range(3):
            row1_grid.columnconfigure(i, weight=1)
        
        # দ্বিতীয় সারির জন্য ২টি কলাম
        row2_grid = ctk.CTkFrame(main_grid, fg_color="transparent")
        row2_grid.pack(fill="x")
        
        for i in range(2):
            row2_grid.columnconfigure(i, weight=1)
        
        # ========== প্রথম সারি (৩টি ফিল্ড) ==========
        
        # 1. ক্লাস সিলেক্টর (প্রথম সারি, কলাম 0)
        ctk.CTkLabel(
            row1_grid,
            text="📚 Select Class",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=0, padx=(0, 5), pady=(0, 2), sticky="w")
        
        class_options = ["Class 3", "Class 4", "Class 5", "Class 6", 
                        "Class 7", "Class 8", "Class 9", "Class 10"]
        self.student_wise_class_var = ctk.StringVar(value="Select Class")
        self.student_wise_class_dropdown = ctk.CTkComboBox(
            row1_grid,
            values=class_options,
            variable=self.student_wise_class_var,
            height=38,
            font=("Inter", 12),
            dropdown_font=("Inter", 12),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color="#3B82F6",
            button_hover_color="#2563EB",
            command=self.load_students_for_student_wise,
            state="normal"
        )
        self.student_wise_class_dropdown.grid(row=1, column=0, padx=(0, 5), pady=(0, 0), sticky="ew")
        
        # 2. স্টুডেন্ট সিলেক্টর (প্রথম সারি, কলাম 1)
        ctk.CTkLabel(
            row1_grid,
            text="👤 Select Student",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=1, padx=5, pady=(0, 2), sticky="w")
        
        self.student_wise_student_var = ctk.StringVar(value="Select Student")
        self.student_wise_student_dropdown = ctk.CTkComboBox(
            row1_grid,
            values=["First select a class"],
            variable=self.student_wise_student_var,
            height=38,
            font=("Inter", 12),
            dropdown_font=("Inter", 12),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color="#3B82F6",
            button_hover_color="#2563EB",
            command=self.load_subject_entries_for_student,
            state="normal"
        )
        self.student_wise_student_dropdown.grid(row=1, column=1, padx=5, pady=(0, 0), sticky="ew")
        
        # 3. পরীক্ষার ধরন (প্রথম সারি, কলাম 2)
        ctk.CTkLabel(
            row1_grid,
            text="📌 Exam Type",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=2, padx=(5, 0), pady=(0, 2), sticky="w")
        
        exam_types = ["Weekly Test", "Monthly Exam", "1st Semester", "2nd Semester", "Final Exam", "Model Test"]
        self.student_wise_exam_type_var = ctk.StringVar(value="Select Exam Type")
        self.student_wise_exam_type_dropdown = ctk.CTkComboBox(
            row1_grid,
            values=exam_types,
            variable=self.student_wise_exam_type_var,
            height=38,
            font=("Inter", 12),
            dropdown_font=("Inter", 12),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040"),
            button_color="#3B82F6",
            button_hover_color="#2563EB",
            state="normal"
        )
        self.student_wise_exam_type_dropdown.grid(row=1, column=2, padx=(5, 0), pady=(0, 0), sticky="ew")
        
        # ========== দ্বিতীয় সারি (২টি ফিল্ড) ==========
        
        # 4. পরীক্ষার বিস্তারিত (দ্বিতীয় সারি, কলাম 0)
        ctk.CTkLabel(
            row2_grid,
            text="📅 Exam Detail",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=0, padx=(0, 5), pady=(0, 2), sticky="w")
        
        self.student_wise_exam_detail_entry = ctk.CTkEntry(
            row2_grid,
            placeholder_text="e.g., W1, W2, Feb, Jun",
            height=38,
            font=("Inter", 12),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        self.student_wise_exam_detail_entry.grid(row=1, column=0, padx=(0, 5), pady=(0, 0), sticky="ew")
        
        # 5. পরীক্ষার তারিখ (দ্বিতীয় সারি, কলাম 1)
        ctk.CTkLabel(
            row2_grid,
            text="📅 Exam Date",
            font=("Inter", 12, "bold"),
            text_color=("gray20", "gray70")
        ).grid(row=0, column=1, padx=(5, 0), pady=(0, 2), sticky="w")

        # ক্যালেন্ডার উইজেট
        from tkcalendar import DateEntry
        self.student_wise_exam_date = DateEntry(
            row2_grid, 
            width=12, 
            background='darkblue',
            foreground='white', 
            borderwidth=2, 
            year=2026,
            date_pattern='yyyy-mm-dd'
        )
        self.student_wise_exam_date.grid(row=1, column=1, padx=(5, 0), pady=(0, 0), sticky="ew")
        
        # ========== সাবজেক্ট মার্কস সেকশন ==========
        marks_section = ctk.CTkFrame(parent, fg_color=("white", "#161B22"), corner_radius=12)
        marks_section.pack(fill="both", expand=True, pady=(0, 15), padx=10)
        
        ctk.CTkLabel(
            marks_section,
            text="📚 Subject Marks Entry",
            font=("Inter", 16, "bold"),
            text_color=("gray20", "gray70")
        ).pack(anchor="w", padx=15, pady=(12, 10))
        
        # সাবজেক্ট লিস্ট কন্টেইনার
        self.subjects_container = ctk.CTkFrame(marks_section, fg_color="transparent")
        self.subjects_container.pack(fill="both", expand=True, padx=15, pady=(0, 15))
        
        # হেডার
        header_frame = ctk.CTkFrame(self.subjects_container, fg_color="transparent")
        header_frame.pack(fill="x", pady=(0, 5))
        
        headers = ["Subject", "Total Marks", "Marks Obtained", "Grade"]
        col_widths = [200, 100, 120, 80]
        
        for i, (header, width) in enumerate(zip(headers, col_widths)):
            ctk.CTkLabel(
                header_frame,
                text=header,
                font=("Inter", 12, "bold"),
                text_color=("gray30", "gray60"),
                width=width
            ).grid(row=0, column=i, padx=5, sticky="w")
        
        # সাবজেক্ট এন্ট্রি ফ্রেম (স্ক্রলযোগ্য)
        self.subject_entries_frame = ctk.CTkScrollableFrame(self.subjects_container, fg_color="transparent", height=250)
        self.subject_entries_frame.pack(fill="both", expand=True)
        
        # সাবজেক্ট এন্ট্রি স্টোর করার জন্য
        self.subject_entries = []
        
        # কমন সাবজেক্ট লিস্ট
        self.all_subjects = [
            "Bangla", "English", "Math", "Science", "Religion", "ICT",
            "Bangladesh & Global Studies", "Physics", "Chemistry", 
            "Biology", "Higher Math", "Agriculture", "Home Science"
        ]
        
        # প্রতিটি সাবজেক্টের জন্য ডিফল্ট এন্ট্রি তৈরি
        self.create_subject_entries()
        
        # ========== বাটন সেকশন ==========
        button_frame = ctk.CTkFrame(parent, fg_color="transparent")
        button_frame.pack(fill="x", pady=(10, 15), padx=10)
        
        # ========== Student Wise Tab-এর Save বাটন ==========
        save_btn = ctk.CTkButton(
            button_frame,
            text="💾 Save All Subjects",
            command=self.save_student_all_subjects,  # ✅ এই মেথডটি কল হবে
            width=150,
            height=40,
            font=("Inter", 13, "bold"),
            fg_color="#10B981",
            hover_color="#059669",
            corner_radius=6
        )
        save_btn.pack(side="left", padx=(0, 8))
        
        # Refresh বাটন
        refresh_btn = ctk.CTkButton(
            button_frame,
            text="🔄 Refresh",
            command=self.refresh_student_marks,
            width=100,
            height=40,
            font=("Inter", 12, "bold"),
            fg_color="#3B82F6",
            hover_color="#2563EB",
            corner_radius=6
        )
        refresh_btn.pack(side="left", padx=(0, 8))
        
        # Clear All বাটন
        clear_btn = ctk.CTkButton(
            button_frame,
            text="🗑️ Clear All",
            command=self.clear_subject_entries,
            width=100,
            height=40,
            font=("Inter", 12, "bold"),
            fg_color="#F59E0B",
            hover_color="#D97706",
            corner_radius=6
        )
        clear_btn.pack(side="left", padx=(0, 8))
        
        # ========== Student Wise Tab-এর Preview বাটন ==========
        preview_btn = ctk.CTkButton(
            button_frame,
            text="👁️ Preview",
            command=lambda: self.preview_student_marksheet(popup_window),  # ✅ সঠিক মেথড
            width=100,
            height=40,
            font=("Inter", 12, "bold"),
            fg_color="#8B5CF6",
            hover_color="#7C3AED",
            corner_radius=6
        )
        preview_btn.pack(side="left", padx=(0, 8))
        
        # Cancel বাটন
        cancel_btn = ctk.CTkButton(
            button_frame,
            text="✖ Cancel",
            command=popup_window.destroy,
            width=100,
            height=40,
            font=("Inter", 12, "bold"),
            fg_color="#EF4444",
            hover_color="#DC2626",
            corner_radius=6
        )
        cancel_btn.pack(side="right", padx=(0, 8))

    # ========== Student-wise Tab এর জন্য হেল্পার মেথডগুলো ==========

    def refresh_student_marks(self):
        """বর্তমান স্টুডেন্টের মার্কস রিফ্রেশ করুন"""
        selected_student = self.student_wise_student_var.get()
        exam_type = self.student_wise_exam_type_var.get()
        exam_detail = self.student_wise_exam_detail_entry.get()
        
        if selected_student == "Select Student" or exam_type == "Select Exam Type" or not exam_detail:
            messagebox.showwarning("Warning", "Please select student and exam details first!")
            return
        
        # আগের এন্ট্রি ক্লিয়ার
        self.clear_subject_entries()
        
        # আবার লোড করুন
        self.load_subject_entries_for_student()
        
        messagebox.showinfo("Success", "Marks data refreshed from database!")


    def load_students_for_student_wise(self, choice=None):
        """Student-wise tab-এ ক্লাস সিলেক্ট করলে স্টুডেন্ট লিস্ট লোড"""
        selected_class = self.student_wise_class_var.get()
        if selected_class == "Select Class":
            return
        
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            cursor.execute("SELECT id, name FROM students WHERE class=? ORDER BY name", (selected_class,))
            students = cursor.fetchall()
            conn.close()
            
            if students:
                student_list = [f"{s[0]} - {s[1]}" for s in students]
                self.student_wise_student_dropdown.configure(values=student_list)
                self.student_wise_student_var.set("Select Student")
            else:
                self.student_wise_student_dropdown.configure(values=["No students found"])
                self.student_wise_student_var.set("No students found")
                
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load students: {str(e)}")


    def create_subject_entries(self):
        """Student-wise tab-এর জন্য সব সাবজেক্টের ডিফল্ট এন্ট্রি তৈরি"""
        # আগের এন্ট্রি ক্লিয়ার
        for widget in self.subject_entries_frame.winfo_children():
            widget.destroy()
        self.subject_entries = []
        
        for subject in self.all_subjects:
            row_frame = ctk.CTkFrame(self.subject_entries_frame, fg_color="transparent")
            row_frame.pack(fill="x", pady=2)
            
            # সাবজেক্ট নাম
            ctk.CTkLabel(
                row_frame,
                text=subject,
                font=("Inter", 12),
                text_color=("gray20", "gray70"),
                width=200,
                anchor="w"
            ).grid(row=0, column=0, padx=5, sticky="w")
            
            # টোটাল মার্কস (ডিফল্ট 100)
            total_entry = ctk.CTkEntry(
                row_frame,
                width=90,
                height=32,
                font=("Inter", 12),
                fg_color=("white", "#2D2D2D"),
                border_color=("#E5E7EB", "#404040")
            )
            total_entry.grid(row=0, column=1, padx=5)
            total_entry.insert(0, "100")
            
            # প্রাপ্ত মার্কস
            obtained_entry = ctk.CTkEntry(
                row_frame,
                width=110,
                height=32,
                font=("Inter", 12),
                fg_color=("white", "#2D2D2D"),
                border_color=("#E5E7EB", "#404040")
            )
            obtained_entry.grid(row=0, column=2, padx=5)
            
            # গ্রেড লেবেল
            grade_label = ctk.CTkLabel(
                row_frame,
                text="-",
                font=("Inter", 12, "bold"),
                text_color=("gray20", "gray70"),
                width=70
            )
            grade_label.grid(row=0, column=3, padx=5)
            
            # এন্ট্রি সংরক্ষণ
            self.subject_entries.append({
                'subject': subject,
                'total': total_entry,
                'obtained': obtained_entry,
                'grade': grade_label
            })
            
            # মার্কস দিলে সাথে সাথে গ্রেড দেখানোর জন্য ইভেন্ট
            obtained_entry.bind('<KeyRelease>', lambda e, idx=len(self.subject_entries)-1: self.update_grade(idx))
            total_entry.bind('<KeyRelease>', lambda e, idx=len(self.subject_entries)-1: self.update_grade(idx))


    def load_subject_entries_for_student(self, choice=None):
        """Student-wise tab-এ স্টুডেন্ট সিলেক্ট করলে আগের মার্কস লোড"""
        selected_student = self.student_wise_student_var.get()
        exam_type = self.student_wise_exam_type_var.get()
        exam_detail = self.student_wise_exam_detail_entry.get()
        
        if selected_student == "Select Student" or exam_type == "Select Exam Type" or not exam_detail:
            return
        
        # স্টুডেন্ট আইডি বের করা
        student_id = selected_student.split(" - ")[0]
        
        # পরীক্ষার নাম তৈরি
        exam_date = self.student_wise_exam_date.get()
        if exam_date:
            exam_name = f"{exam_type} ({exam_detail}) - {exam_date}"
        else:
            exam_name = f"{exam_type} ({exam_detail})"
        
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            
            # আগের মার্কস লোড
            cursor.execute("""
                SELECT subject_name, marks_obtained, total_marks 
                FROM marks 
                WHERE student_id=? AND exam_name=?
            """, (student_id, exam_name))
            
            existing_marks = cursor.fetchall()
            conn.close()
            
            # আগের মার্কস থাকলে সেট করে দেওয়া
            self.clear_subject_entries()
            
            for entry in self.subject_entries:
                for subj, obtained, total in existing_marks:
                    if entry['subject'] == subj:
                        entry['obtained'].insert(0, str(obtained))
                        entry['total'].delete(0, 'end')
                        entry['total'].insert(0, str(total))
                        self.update_grade_for_entry(entry)
                        break
                        
        except Exception as e:
            print(f"Error loading marks: {e}")


    def update_grade(self, index):
        """একটি সাবজেক্টের জন্য গ্রেড আপডেট"""
        if index < len(self.subject_entries):
            entry = self.subject_entries[index]
            self.update_grade_for_entry(entry)


    def update_grade_for_entry(self, entry):
        """এন্ট্রি থেকে গ্রেড ক্যালকুলেট ও আপডেট"""
        try:
            obtained = float(entry['obtained'].get()) if entry['obtained'].get() else 0
            total = float(entry['total'].get()) if entry['total'].get() else 100
            
            if obtained > 0 and total > 0:
                percentage = (obtained / total) * 100
                
                if percentage >= 80:
                    grade = "A+"
                elif percentage >= 70:
                    grade = "A"
                elif percentage >= 60:
                    grade = "A-"
                elif percentage >= 50:
                    grade = "B"
                elif percentage >= 40:
                    grade = "C"
                elif percentage >= 33:
                    grade = "D"
                else:
                    grade = "F"
                
                entry['grade'].configure(text=grade, text_color="#10B981" if grade != "F" else "#EF4444")
            else:
                entry['grade'].configure(text="-")
                
        except ValueError:
            entry['grade'].configure(text="-")
            
    def clear_subject_entries(self):
        """Student-wise tab-এ সব সাবজেক্ট এন্ট্রি ক্লিয়ার"""
        for entry in self.subject_entries:
            entry['obtained'].delete(0, 'end')
            entry['total'].delete(0, 'end')
            entry['total'].insert(0, "100")
            entry['grade'].configure(text="-")

    def preview_student_marksheet(self, popup_window):
        """Student-wise tab-এ মার্কশিট প্রিভিউ"""
        selected_student = self.student_wise_student_var.get()
        if selected_student == "Select Student":
            messagebox.showwarning("Warning", "Please select a student first!")
            return
        
        # প্রিভিউ উইন্ডো
        preview = ctk.CTkToplevel(popup_window)
        preview.title("📄 Marksheet Preview")
        preview.geometry("600x500")
        preview.transient(popup_window)
        preview.grab_set()
        
        # সেন্টার পজিশন
        preview.update_idletasks()
        x = (preview.winfo_screenwidth() // 2) - (600 // 2)
        y = (preview.winfo_screenheight() // 2) - (500 // 2)
        preview.geometry(f"+{x}+{y}")
        
        # হেডার
        ctk.CTkLabel(
            preview,
            text="Marksheet Preview",
            font=("Inter", 20, "bold"),
            text_color=("#1E40AF", "#60A5FA")  # ডার্ক মোডে হালকা নীল
        ).pack(pady=20)
        
        # স্টুডেন্ট তথ্য
        info_frame = ctk.CTkFrame(preview, fg_color=("#F3F4F6", "#1E293B"))  # ডার্ক মোডে গাঢ় ধূসর
        info_frame.pack(fill="x", padx=30, pady=10)
        
        student_id = selected_student.split(" - ")[0]
        student_name = selected_student.split(" - ")[1]
        
        ctk.CTkLabel(
            info_frame,
            text=f"Student: {student_name} (ID: {student_id})",
            font=("Inter", 14),
            text_color=("#1F2937", "#F8FAFC")  # ডার্ক মোডে সাদা, লাইট মোডে গাঢ়
        ).pack(pady=10)
        
        # টেবিল হেডার
        table_frame = ctk.CTkFrame(preview, fg_color="transparent")
        table_frame.pack(fill="both", expand=True, padx=30, pady=10)
        
        headers = ["Subject", "Total", "Obtained", "Grade"]
        for i, header in enumerate(headers):
            ctk.CTkLabel(
                table_frame,
                text=header,
                font=("Inter", 12, "bold"),
                text_color=("#1E40AF", "#93C5FD")  # ডার্ক মোডে হালকা নীল
            ).grid(row=0, column=i, padx=10, pady=5, sticky="w")
        
        # সাবজেক্ট লিস্ট
        row = 1
        total_obtained = 0
        total_full = 0
        
        for entry in self.subject_entries:
            subject = entry['subject']
            obtained = entry['obtained'].get()
            total = entry['total'].get()
            grade = entry['grade'].cget("text")
            
            if obtained:
                ctk.CTkLabel(
                    table_frame,
                    text=subject,
                    font=("Inter", 11),
                    text_color=("#334155", "#E2E8F0")  # ডার্ক মোডে হালকা
                ).grid(row=row, column=0, padx=10, pady=2, sticky="w")
                
                ctk.CTkLabel(
                    table_frame,
                    text=total,
                    font=("Inter", 11),
                    text_color=("#334155", "#E2E8F0")  # ডার্ক মোডে হালকা
                ).grid(row=row, column=1, padx=10, pady=2, sticky="w")
                
                ctk.CTkLabel(
                    table_frame,
                    text=obtained,
                    font=("Inter", 11),
                    text_color=("#334155", "#E2E8F0")  # ডার্ক মোডে হালকা
                ).grid(row=row, column=2, padx=10, pady=2, sticky="w")
                
                # গ্রেডের জন্য আলাদা কালার (উভয় মোডে স্পষ্ট)
                if grade == "F":
                    grade_color = "#DC2626"  # লাল
                else:
                    grade_color = "#059669"  # সবুজ
                    
                ctk.CTkLabel(
                    table_frame,
                    text=grade,
                    font=("Inter", 11, "bold"),
                    text_color=grade_color
                ).grid(row=row, column=3, padx=10, pady=2, sticky="w")
                
                try:
                    total_obtained += float(obtained)
                    total_full += float(total) if total else 100
                except:
                    pass
                
                row += 1
        
        # সামারি
        if row > 1:
            summary_frame = ctk.CTkFrame(preview, fg_color=("#F3F4F6", "#1E293B"))  # ডার্ক মোডে গাঢ়
            summary_frame.pack(fill="x", padx=30, pady=10)
            
            percentage = (total_obtained / total_full * 100) if total_full > 0 else 0
            
            ctk.CTkLabel(
                summary_frame,
                text=f"Total: {total_obtained:.1f}/{total_full:.1f} | Percentage: {percentage:.1f}%",
                font=("Inter", 13, "bold"),
                text_color=("#1E40AF", "#93C5FD")  # ডার্ক মোডে হালকা নীল
            ).pack(pady=10)
        
        # ক্লোজ বাটন
        ctk.CTkButton(
            preview,
            text="Close",
            command=preview.destroy,
            width=100,
            fg_color="#EF4444",
            hover_color="#DC2626"
        ).pack(pady=20)


    def save_student_all_subjects(self):
        """Student-wise tab-এ একজন স্টুডেন্টের সব সাবজেক্টের মার্কস সংরক্ষণ"""
        # ভ্যালিডেশন
        selected_class = self.student_wise_class_var.get()
        selected_student = self.student_wise_student_var.get()
        exam_type = self.student_wise_exam_type_var.get()
        exam_detail = self.student_wise_exam_detail_entry.get()
        exam_date = self.student_wise_exam_date.get()  # DateEntry widget এর জন্য get() ব্যবহার করুন
        
        if selected_class == "Select Class":
            messagebox.showwarning("Input Error", "Please select a class!")
            return
        
        if selected_student == "Select Student":
            messagebox.showwarning("Input Error", "Please select a student!")
            return
        
        if exam_type == "Select Exam Type":
            messagebox.showwarning("Input Error", "Please select an exam type!")
            return
        
        if not exam_detail:
            messagebox.showwarning("Input Error", "Please enter exam detail!")
            return
        
        # স্টুডেন্ট আইডি বের করা
        student_id = selected_student.split(" - ")[0]
        student_name = selected_student.split(" - ")[1]
        
        # পরীক্ষার নাম তৈরি
        if exam_date:
            exam_name = f"{exam_type} ({exam_detail}) - {exam_date}"
        else:
            exam_name = f"{exam_type} ({exam_detail})"
        
        try:
            conn = sqlite3.connect(DB_PATH, timeout=10)
            cursor = conn.cursor()
            
            # total_marks কলাম চেক
            try:
                cursor.execute("ALTER TABLE marks ADD COLUMN total_marks REAL")
            except sqlite3.OperationalError:
                pass
            
            saved_count = 0
            error_subjects = []
            
            for entry in self.subject_entries:
                subject = entry['subject']
                obtained_str = entry['obtained'].get()
                total_str = entry['total'].get()
                
                if not obtained_str:  # যদি মার্কস না দেওয়া থাকে, স্কিপ
                    continue
                
                try:
                    obtained = float(obtained_str)
                    total = float(total_str) if total_str else 100
                    
                    if obtained > total:
                        error_subjects.append(f"{subject}: Marks exceed total")
                        continue
                    
                    # গ্রেড ক্যালকুলেশন
                    percentage = (obtained / total) * 100
                    
                    if percentage >= 80:
                        grade, gpa = "A+", 5.0
                    elif percentage >= 70:
                        grade, gpa = "A", 4.0
                    elif percentage >= 60:
                        grade, gpa = "A-", 3.5
                    elif percentage >= 50:
                        grade, gpa = "B", 3.0
                    elif percentage >= 40:
                        grade, gpa = "C", 2.0
                    elif percentage >= 33:
                        grade, gpa = "D", 1.0
                    else:
                        grade, gpa = "F", 0.0
                    
                    # ডুপ্লিকেট চেক ও ইনসার্ট/আপডেট
                    cursor.execute("""SELECT id FROM marks 
                                    WHERE student_id=? AND exam_name=? AND subject_name=?""",
                                (student_id, exam_name, subject))
                    
                    if cursor.fetchone():
                        # আপডেট
                        cursor.execute("""UPDATE marks 
                                        SET marks_obtained=?, total_marks=?, grade=?, gpa=?
                                        WHERE student_id=? AND exam_name=? AND subject_name=?""",
                                    (obtained, total, grade, gpa, student_id, exam_name, subject))
                    else:
                        # ইনসার্ট
                        cursor.execute("""INSERT INTO marks 
                                        (student_id, exam_name, subject_name, marks_obtained, total_marks, grade, gpa) 
                                        VALUES (?,?,?,?,?,?,?)""",
                                    (student_id, exam_name, subject, obtained, total, grade, gpa))
                    
                    saved_count += 1
                    
                except ValueError:
                    error_subjects.append(f"{subject}: Invalid number format")
                except Exception as e:
                    error_subjects.append(f"{subject}: {str(e)}")
            
            conn.commit()
            conn.close()
            
            # রেজাল্ট দেখানো
            if saved_count > 0:
                if error_subjects:
                    error_msg = "\n".join(error_subjects[:5])
                    if len(error_subjects) > 5:
                        error_msg += f"\n...and {len(error_subjects)-5} more errors"
                    messagebox.showwarning("Partial Success", 
                        f"✅ {saved_count} subjects saved for {student_name}!\n\n"
                        f"❌ Errors:\n{error_msg}")
                else:
                    messagebox.showinfo("✅ Success", 
                        f"All {saved_count} subjects saved for {student_name}!\n\n"
                        f"Class: {selected_class}\n"
                        f"Exam: {exam_name}")
                
                # জিজ্ঞেস করুন আরেকটি স্টুডেন্টের জন্য যোগ করবেন কিনা
                if messagebox.askyesno("Continue?", "Do you want to add marks for another student?"):
                    self.clear_subject_entries()
                    self.student_wise_student_var.set("Select Student")
                else:
                    # Exam Results টেবিল রিফ্রেশ
                    if hasattr(self, 'show_exam_results'):
                        self.show_exam_results()
            else:
                messagebox.showerror("Error", "No subjects saved! Please enter marks.")
                
        except Exception as e:
            messagebox.showerror("Error", f"Database error: {str(e)}")


    # ========== Subject-wise Tab এর জন্য হেল্পার মেথড (আগের লজিক intact) ==========

    def load_students_by_class(self, choice=None):
        """ক্লাস সিলেক্ট করলে স্টুডেন্ট লিস্ট লোড হবে (Subject-wise tab-এর জন্য)"""
        selected_class = self.class_var.get()
        if selected_class == "Select Class":
            return
        
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            cursor.execute("SELECT id, name FROM students WHERE class=? ORDER BY name", (selected_class,))
            students = cursor.fetchall()
            conn.close()
            
            # পুরোনো এন্ট্রি ক্লিয়ার
            self.clear_student_list()
            
            # নতুন স্টুডেন্ট এন্ট্রি তৈরি
            for i, (student_id, student_name) in enumerate(students, 1):
                row_frame = ctk.CTkFrame(self.students_container, fg_color="transparent")
                row_frame.pack(fill="x", pady=1)
                
                # SL
                ctk.CTkLabel(row_frame, text=str(i), width=40, anchor="w").grid(row=0, column=0, padx=2)
                
                # ID
                ctk.CTkLabel(row_frame, text=student_id, width=80, anchor="w").grid(row=0, column=1, padx=2)
                
                # Name
                ctk.CTkLabel(row_frame, text=student_name, width=200, anchor="w").grid(row=0, column=2, padx=2)
                
                # Marks Entry
                marks_entry = ctk.CTkEntry(row_frame, width=110, placeholder_text="Marks")
                marks_entry.grid(row=0, column=3, padx=2)
                
                # Grade (auto-calculated)
                grade_label = ctk.CTkLabel(row_frame, text="-", width=70, anchor="w")
                grade_label.grid(row=0, column=4, padx=2)
                
                # Store entry
                self.student_entries.append({
                    'student_id': student_id,
                    'student_name': student_name,
                    'marks_entry': marks_entry,
                    'grade_label': grade_label
                })
                
                # Event for auto-grade calculation
                marks_entry.bind('<KeyRelease>', lambda e, idx=len(self.student_entries)-1: self.update_student_grade(idx))
                
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load students: {str(e)}")


    def clear_student_list(self):
        """Subject-wise tab-এ স্টুডেন্ট লিস্ট ক্লিয়ার"""
        for widget in self.students_container.winfo_children():
            widget.destroy()
        self.student_entries = []


    def update_student_grade(self, index):
        """Subject-wise tab-এ স্টুডেন্টের গ্রেড আপডেট"""
        entry = self.student_entries[index]
        try:
            marks = float(entry['marks_entry'].get()) if entry['marks_entry'].get() else 0
            total_str = self.total_marks_entry.get()
            total = float(total_str) if total_str else 100
            
            if marks > 0:
                percentage = (marks / total) * 100
                if percentage >= 80:
                    grade = "A+"
                elif percentage >= 70:
                    grade = "A"
                elif percentage >= 60:
                    grade = "A-"
                elif percentage >= 50:
                    grade = "B"
                elif percentage >= 40:
                    grade = "C"
                elif percentage >= 33:
                    grade = "D"
                else:
                    grade = "F"
                
                entry['grade_label'].configure(text=grade, text_color="#10B981" if grade != "F" else "#EF4444")
            else:
                entry['grade_label'].configure(text="-")
        except:
            entry['grade_label'].configure(text="-")


    def save_subject_wise_marks(self):
        """Subject-wise tab-এ সব মার্কস সংরক্ষণ (আপডেটেড ভার্সন)"""
        try:
            exam_type = self.exam_type_var.get()
            exam_detail = self.exam_detail_entry.get()
            # ✅ সঠিক ডেট ভেরিয়েবল ব্যবহার করা হয়েছে
            exam_date = self.subject_wise_exam_date.get() if hasattr(self, 'subject_wise_exam_date') else ""
            subject = self.subject_var.get()
            total_str = self.total_marks_entry.get()
            selected_class = self.class_var.get()

            # ভ্যালিডেশন
            if selected_class == "Select Class":
                messagebox.showwarning("Input Error", "Please select a class!")
                return
                
            if exam_type == "Select Exam Type":
                messagebox.showwarning("Input Error", "Please select an exam type!")
                return
                
            if not exam_detail:
                messagebox.showwarning("Input Error", "Please enter exam detail!")
                return
                
            if subject == "Select Subject":
                messagebox.showwarning("Input Error", "Please select a subject!")
                return
                
            if not total_str:
                messagebox.showwarning("Input Error", "Please enter total marks!")
                return
            
            if not self.student_entries:
                messagebox.showwarning("Input Error", "No students found for this class!")
                return
            
            total = float(total_str)
            
            # পরীক্ষার নাম ফরম্যাট
            if exam_date:
                exam_name = f"{exam_type} ({exam_detail}) - {exam_date}"
            else:
                exam_name = f"{exam_type} ({exam_detail})"
            
            # ডাটাবেজ কানেকশন
            conn = sqlite3.connect(DB_PATH, timeout=10)
            cursor = conn.cursor()
            
            # marks টেবিলে প্রয়োজনীয় কলাম আছে কিনা চেক
            try:
                cursor.execute("ALTER TABLE marks ADD COLUMN total_marks REAL")
            except sqlite3.OperationalError:
                pass
            
            try:
                cursor.execute("ALTER TABLE marks ADD COLUMN grade TEXT")
            except sqlite3.OperationalError:
                pass
            
            try:
                cursor.execute("ALTER TABLE marks ADD COLUMN gpa REAL")
            except sqlite3.OperationalError:
                pass
            
            success_count = 0
            error_students = []
            updated_count = 0
            inserted_count = 0
            
            # প্রতিটি স্টুডেন্টের জন্য ডাটা ইনসার্ট/আপডেট
            for entry_dict in self.student_entries:
                student_id = entry_dict['student_id']
                marks = entry_dict['marks_entry'].get()
                
                if not marks:
                    error_students.append(f"{student_id}: Marks not entered")
                    continue
                
                try:
                    obtained = float(marks)
                    
                    if obtained > total:
                        error_students.append(f"{student_id}: Marks exceed total")
                        continue
                    
                    # গ্রেড ক্যালকুলেশন
                    percentage = (obtained / total) * 100
                    
                    if percentage >= 80:
                        grade, gpa = "A+", 5.0
                    elif percentage >= 70:
                        grade, gpa = "A", 4.0
                    elif percentage >= 60:
                        grade, gpa = "A-", 3.5
                    elif percentage >= 50:
                        grade, gpa = "B", 3.0
                    elif percentage >= 40:
                        grade, gpa = "C", 2.0
                    elif percentage >= 33:
                        grade, gpa = "D", 1.0
                    else:
                        grade, gpa = "F", 0.0
                    
                    # ✅ ডুপ্লিকেট চেক - ইতিমধ্যে ডাটা আছে কিনা
                    cursor.execute("""
                        SELECT id FROM marks 
                        WHERE student_id=? AND exam_name=? AND subject_name=?
                    """, (student_id, exam_name, subject))
                    
                    existing = cursor.fetchone()
                    
                    if existing:
                        # ✅ আপডেট existing record
                        cursor.execute("""
                            UPDATE marks 
                            SET marks_obtained=?, total_marks=?, grade=?, gpa=?
                            WHERE student_id=? AND exam_name=? AND subject_name=?
                        """, (obtained, total, grade, gpa, student_id, exam_name, subject))
                        updated_count += 1
                    else:
                        # ✅ ইনসার্ট new record
                        cursor.execute("""
                            INSERT INTO marks 
                            (student_id, exam_name, subject_name, marks_obtained, total_marks, grade, gpa) 
                            VALUES (?,?,?,?,?,?,?)
                        """, (student_id, exam_name, subject, obtained, total, grade, gpa))
                        inserted_count += 1
                    
                    success_count += 1
                    
                except ValueError:
                    error_students.append(f"{student_id}: Invalid number format")
                except Exception as e:
                    error_students.append(f"{student_id}: {str(e)}")
            
            conn.commit()
            conn.close()
            
            # রেজাল্ট দেখানো
            if success_count > 0:
                result_message = f"✅ {success_count} students processed successfully!\n"
                result_message += f"   ➡️ New entries: {inserted_count}\n"
                result_message += f"   ➡️ Updated: {updated_count}\n\n"
                result_message += f"📚 Class: {selected_class}\n"
                result_message += f"📖 Subject: {subject}\n"
                result_message += f"📝 Exam: {exam_name}"
                
                if error_students:
                    error_msg = "\n".join(error_students[:5])
                    if len(error_students) > 5:
                        error_msg += f"\n...and {len(error_students)-5} more errors"
                    messagebox.showwarning("Partial Success", 
                        f"{result_message}\n\n❌ Failed students:\n{error_msg}")
                else:
                    messagebox.showinfo("✅ Success", result_message)
                
                # ✅ সফলভাবে সেভ করার পর ফর্ম ক্লিয়ার করার অপশন
                if messagebox.askyesno("Continue?", "Do you want to clear the form and add more marks?"):
                    self.clear_subject_wise_form()
                else:
                    # Exam Results টেবিল রিফ্রেশ
                    if hasattr(self, 'show_exam_results'):
                        self.show_exam_results()
            else:
                messagebox.showerror("Error", 
                    f"No students saved!\n\nErrors:\n" + "\n".join(error_students[:5]))
                
        except ValueError:
            messagebox.showerror("Error", "Please enter valid numbers for total marks.")
        except Exception as e:
            messagebox.showerror("Error", f"Something went wrong: {str(e)}")


    def preview_marksheet(self, popup_window):
        """Subject-wise tab-এর জন্য প্রিভিউ (আগের লজিক)"""
        messagebox.showinfo("Preview", "Preview functionality will be implemented here.")

    def preview_marksheet(self, parent_popup):
        """মার্কশিট প্রিভিউ দেখানোর ফাংশন"""
        try:
            exam_type = self.exam_type_var.get()
            exam_detail = self.exam_detail_entry.get()
            exam_date = self.exam_date_entry.get()
            subject = self.subject_var.get()
            total_str = self.total_marks_entry.get()
            selected_class = self.class_var.get()

            # ভ্যালিডেশন
            if selected_class == "Select Class":
                messagebox.showwarning("Preview Error", "Please select a class!")
                return
                
            if exam_type == "Select Exam Type":
                messagebox.showwarning("Preview Error", "Please select an exam type!")
                return
                
            if not exam_detail:
                messagebox.showwarning("Preview Error", "Please enter exam detail!")
                return
                
            if subject == "Select Subject":
                messagebox.showwarning("Preview Error", "Please select a subject!")
                return
                
            if not total_str:
                messagebox.showwarning("Preview Error", "Please enter total marks!")
                return
            
            total = float(total_str)
            
            if not self.student_entries:
                messagebox.showwarning("Preview Error", "No students loaded!")
                return
            
            # পরীক্ষার নাম ফরম্যাট
            if exam_date:
                exam_name = f"{exam_type} ({exam_detail}) - {exam_date}"
            else:
                exam_name = f"{exam_type} ({exam_detail})"
            
            # প্রিভিউ টেক্সট তৈরি
            preview_text = f"📋 {exam_name}\n"
            preview_text += f"📚 Subject: {subject} | Total: {total}\n"
            preview_text += f"👥 Class: {selected_class}\n"
            preview_text += "-" * 50 + "\n"
            preview_text += f"{'ID':<10} {'Name':<20} {'Marks':<8} {'Grade':<5}\n"
            preview_text += "-" * 50 + "\n"
            
            marks_count = 0
            for entry in self.student_entries:
                student_id = entry['student_id']
                student_name = entry['student_name'][:15] + "..." if len(entry['student_name']) > 15 else entry['student_name']
                marks = entry['marks_entry'].get()
                grade = entry['grade_label'].cget("text")
                
                if marks:
                    preview_text += f"{student_id:<10} {student_name:<20} {marks:<8} {grade:<5}\n"
                    marks_count += 1
                else:
                    preview_text += f"{student_id:<10} {student_name:<20} {'-':<8} {'-':<5}\n"
            
            preview_text += "-" * 50 + f"\nTotal Students: {len(self.student_entries)} | Marks Entered: {marks_count}"
            
            # প্রিভিউ পপআপ
            preview_popup = ctk.CTkToplevel(parent_popup)
            preview_popup.title("🔍 Marksheet Preview")
            preview_popup.geometry("600x500")
            preview_popup.resizable(True, True)
            
            # সেন্টার পজিশন
            preview_popup.update_idletasks()
            x = (preview_popup.winfo_screenwidth() // 2) - (600 // 2)
            y = (preview_popup.winfo_screenheight() // 2) - (500 // 2)
            preview_popup.geometry(f"+{x}+{y}")
            
            preview_popup.grab_set()
            preview_popup.focus_set()
            
            # হেডার
            preview_header = ctk.CTkFrame(preview_popup, fg_color="#8B5CF6", height=50, corner_radius=0)
            preview_header.pack(fill="x")
            preview_header.pack_propagate(False)
            
            ctk.CTkLabel(
                preview_header,
                text="🔍 Marksheet Preview",
                font=("Inter", 18, "bold"),
                text_color="white"
            ).pack(pady=12)
            
            # প্রিভিউ টেক্সট (স্ক্রলেবল)
            preview_text_frame = ctk.CTkScrollableFrame(preview_popup, fg_color=("white", "#161B22"), corner_radius=10)
            preview_text_frame.pack(fill="both", expand=True, padx=20, pady=20)
            
            preview_label = ctk.CTkLabel(
                preview_text_frame,
                text=preview_text,
                font=("Courier", 11),
                text_color=("gray20", "gray70"),
                justify="left",
                anchor="nw"
            )
            preview_label.pack(fill="both", expand=True, padx=10, pady=10)
            
            # ক্লোজ বাটন
            close_btn = ctk.CTkButton(
                preview_popup,
                text="✖ Close Preview",
                command=preview_popup.destroy,
                width=120,
                height=35,
                font=("Inter", 12, "bold"),
                fg_color="#EF4444",
                hover_color="#DC2626",
                corner_radius=6
            )
            close_btn.pack(pady=(0, 15))
            
        except ValueError:
            messagebox.showerror("Error", "Please enter valid numbers for total marks.")
        except Exception as e:
            messagebox.showerror("Error", f"Preview failed: {str(e)}")

    def load_students_by_class(self, selected_class=None):
        """ক্লাস অনুযায়ী স্টুডেন্ট লিস্ট লোড করা"""
        if not selected_class or selected_class == "Select Class":
            return
        
        # পুরোনো এন্ট্রি ক্লিয়ার
        self.clear_student_list()
        
        # ডাটাবেজ থেকে স্টুডেন্ট আনা
        conn = sqlite3.connect(DB_PATH, timeout=5)
        students = conn.execute("SELECT id, name FROM students WHERE class=? AND status='Active' ORDER BY name", 
                            (selected_class,)).fetchall()
        conn.close()
        
        if not students:
            ctk.CTkLabel(
                self.students_container,
                text="No active students found in this class",
                font=("Inter", 12),
                text_color=("gray50", "gray40")
            ).pack(pady=20)
            return
        
        # প্রতিটি স্টুডেন্টের জন্য রো তৈরি
        for idx, (student_id, student_name) in enumerate(students):
            row_frame = ctk.CTkFrame(self.students_container, fg_color="transparent")
            row_frame.pack(fill="x", pady=2)
            
            # ক্রমিক নং
            ctk.CTkLabel(
                row_frame,
                text=str(idx + 1),
                font=("Inter", 11),
                width=40
            ).pack(side="left", padx=(0, 5))
            
            # আইডি
            ctk.CTkLabel(
                row_frame,
                text=student_id,
                font=("Inter", 11, "bold"),
                width=80
            ).pack(side="left", padx=(0, 5))
            
            # নাম
            ctk.CTkLabel(
                row_frame,
                text=student_name,
                font=("Inter", 11),
                width=200,
                anchor="w"
            ).pack(side="left", padx=(0, 5))
            
            # নম্বর ইনপুট
            marks_entry = ctk.CTkEntry(
                row_frame,
                placeholder_text="Marks",
                width=120,
                height=32,
                font=("Inter", 11)
            )
            marks_entry.pack(side="left", padx=(0, 5))
            
            # গ্রেড লেবেল
            grade_label = ctk.CTkLabel(
                row_frame,
                text="",
                font=("Inter", 11, "bold"),
                width=80
            )
            grade_label.pack(side="left")
            
            # প্রিভিউ আপডেট ফাংশন
            def update_grade(entry=marks_entry, label=grade_label):
                try:
                    total = self.total_marks_entry.get()
                    marks = entry.get()
                    if total and marks:
                        total_f = float(total)
                        marks_f = float(marks)
                        if marks_f <= total_f:
                            percentage = (marks_f / total_f) * 100
                            if percentage >= 80:
                                grade = "A+"
                            elif percentage >= 70:
                                grade = "A"
                            elif percentage >= 60:
                                grade = "A-"
                            elif percentage >= 50:
                                grade = "B"
                            elif percentage >= 40:
                                grade = "C"
                            elif percentage >= 33:
                                grade = "D"
                            else:
                                grade = "F"
                            label.configure(text=grade)
                        else:
                            label.configure(text="Error", text_color="#EF4444")
                    else:
                        label.configure(text="")
                except:
                    label.configure(text="")
            
            marks_entry.bind("<KeyRelease>", lambda e, entry=marks_entry, label=grade_label: update_grade(entry, label))
            
            # স্টুডেন্ট এন্ট্রি স্টোর
            self.student_entries.append({
                'student_id': student_id,
                'student_name': student_name,
                'marks_entry': marks_entry,
                'grade_label': grade_label
            })

    def clear_student_list(self):
        """স্টুডেন্ট লিস্ট ক্লিয়ার"""
        for widget in self.students_container.winfo_children():
            widget.destroy()
        self.student_entries = []

    def load_students_by_class(self, selected_class=None):
        """ক্লাস অনুযায়ী স্টুডেন্ট লিস্ট লোড করা"""
        if not selected_class or selected_class == "Select Class":
            return
        
        # পুরোনো এন্ট্রি ক্লিয়ার
        self.clear_student_list()
        
        # ডাটাবেজ থেকে স্টুডেন্ট আনা
        conn = sqlite3.connect(DB_PATH, timeout=5)
        students = conn.execute("SELECT id, name FROM students WHERE class=? AND status='Active' ORDER BY name", 
                            (selected_class,)).fetchall()
        conn.close()
        
        if not students:
            ctk.CTkLabel(
                self.students_container,
                text="No active students found in this class",
                font=("Inter", 12),
                text_color=("gray50", "gray40")
            ).pack(pady=20)
            return
        
        # প্রতিটি স্টুডেন্টের জন্য রো তৈরি
        for idx, (student_id, student_name) in enumerate(students):
            row_frame = ctk.CTkFrame(self.students_container, fg_color="transparent")
            row_frame.pack(fill="x", pady=2)
            
            # ক্রমিক নং
            ctk.CTkLabel(
                row_frame,
                text=str(idx + 1),
                font=("Inter", 11),
                width=40
            ).pack(side="left", padx=(0, 5))
            
            # আইডি
            ctk.CTkLabel(
                row_frame,
                text=student_id,
                font=("Inter", 11, "bold"),
                width=80
            ).pack(side="left", padx=(0, 5))
            
            # নাম
            ctk.CTkLabel(
                row_frame,
                text=student_name,
                font=("Inter", 11),
                width=200,
                anchor="w"
            ).pack(side="left", padx=(0, 5))
            
            # নম্বর ইনপুট
            marks_entry = ctk.CTkEntry(
                row_frame,
                placeholder_text="Marks",
                width=120,
                height=32,
                font=("Inter", 11)
            )
            marks_entry.pack(side="left", padx=(0, 5))
            
            # গ্রেড লেবেল
            grade_label = ctk.CTkLabel(
                row_frame,
                text="",
                font=("Inter", 11, "bold"),
                width=80
            )
            grade_label.pack(side="left")
            
            # প্রিভিউ আপডেট ফাংশন
            def update_grade(entry=marks_entry, label=grade_label):
                try:
                    total = self.total_marks_entry.get()
                    marks = entry.get()
                    if total and marks:
                        total_f = float(total)
                        marks_f = float(marks)
                        if marks_f <= total_f:
                            percentage = (marks_f / total_f) * 100
                            if percentage >= 80:
                                grade = "A+"
                            elif percentage >= 70:
                                grade = "A"
                            elif percentage >= 60:
                                grade = "A-"
                            elif percentage >= 50:
                                grade = "B"
                            elif percentage >= 40:
                                grade = "C"
                            elif percentage >= 33:
                                grade = "D"
                            else:
                                grade = "F"
                            label.configure(text=grade)
                        else:
                            label.configure(text="Error", text_color="#EF4444")
                    else:
                        label.configure(text="")
                except:
                    label.configure(text="")
            
            marks_entry.bind("<KeyRelease>", lambda e, entry=marks_entry, label=grade_label: update_grade(entry, label))
            
            # স্টুডেন্ট এন্ট্রি স্টোর
            self.student_entries.append({
                'student_id': student_id,
                'student_name': student_name,
                'marks_entry': marks_entry,
                'grade_label': grade_label
            })

    def clear_student_list(self):
        """স্টুডেন্ট লিস্ট ক্লিয়ার"""
        for widget in self.students_container.winfo_children():
            widget.destroy()
        self.student_entries = []
        
    def show_exam_results(self):
        self.clear_container()
        from tkinter import ttk
        
        # মেইন টাইটেল
        ctk.CTkLabel(self.container, text="Exam Management & Reports", font=("Inter", 28, "bold"), text_color="#1E40AF").pack(anchor="w", pady=(0, 20))

        # কন্ট্রোল বার (সাদা বক্স)
        control_bar = ctk.CTkFrame(self.container, fg_color="#FFFFFF", corner_radius=12, height=80)
        control_bar.pack(fill="x", pady=(0, 15))
        control_bar.pack_propagate(False)

        # সার্চ বক্স
        self.search_sid = ctk.CTkEntry(control_bar, placeholder_text="Enter Student ID...", width=160, height=40)
        self.search_sid.pack(side="left", padx=15, pady=20)

        # বাটনগুলো - আগের সব লজিক ঠিক আছে
        ctk.CTkButton(control_bar, text="Search", width=90, height=40, fg_color="#3B82F6", command=self.load_exam_data).pack(side="left", padx=5)
        ctk.CTkButton(control_bar, text="+ Add Marks", width=120, height=40, fg_color="#10B981", command=self.add_marks_popup).pack(side="left", padx=5)
        
        # এটি এখন নতুন পপআপ ওপেন করবে ফিল্টার করার জন্য
        ctk.CTkButton(control_bar, text="Print Marksheet", width=130, height=40, fg_color="#E11D48", command=self.print_filter_popup).pack(side="left", padx=5)

        # টেবিল সেকশন (Exam Name কলাম যুক্ত)
        table_container = ctk.CTkFrame(self.container, fg_color="white", corner_radius=15)
        table_container.pack(fill="both", expand=True)

        # কলাম লিস্ট (৬টি কলাম)
        columns = ("ID", "Exam Name", "Subject", "Marks", "Grade", "GPA")
        self.result_tree = ttk.Treeview(table_container, columns=columns, show="headings")
        
        style = ttk.Style()
        style.configure("Treeview", rowheight=35, font=("Inter", 11))
        style.configure("Treeview.Heading", font=("Inter", 12, "bold"))

        for col in columns:
            self.result_tree.heading(col, text=col)
            # Exam Name কলামকে একটু বেশি জায়গা দেওয়া হয়েছে
            width = 150 if col == "Exam Name" else 100
            self.result_tree.column(col, anchor="center", width=width)
        
        self.result_tree.pack(fill="both", expand=True, padx=15, pady=15)

        # ডাটা লোড করা
        self.load_exam_data()
        
    def print_filter_popup(self):
        # টেবিল থেকে সিলেক্টেড আইডি নেওয়া
        selected = self.result_tree.selection()
        default_id = ""
        if selected:
            default_id = self.result_tree.item(selected[0])['values'][0]

        pop = ctk.CTkToplevel(self)
        pop.geometry("400x450")  # উচ্চতা বাড়ানো হয়েছে
        pop.title("Filter & Print Marksheet")
        pop.attributes("-topmost", True)
        pop.resizable(True, True)

        ctk.CTkLabel(pop, text="Marksheet Filter", font=("Inter", 20, "bold")).pack(pady=20)

        # ✅ Student ID লেবেল
        ctk.CTkLabel(pop, text="Student ID:", font=("Inter", 12)).pack(anchor="w", padx=75)
        sid_input = ctk.CTkEntry(pop, placeholder_text="Enter Student ID", width=250)
        sid_input.pack(pady=5)
        sid_input.insert(0, default_id)

        # ডাটাবেজ থেকে ইউনিক পরীক্ষার তালিকা আনা
        exams = []
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            res = conn.execute("SELECT DISTINCT exam_name FROM marks WHERE exam_name IS NOT NULL AND exam_name != ''").fetchall()
            conn.close()
            exams = [str(r[0]) for r in res]
        except Exception as e:
            print(f"Database fetch error: {e}")

        if not exams:
            exams = ["No Exam Found"]

        ctk.CTkLabel(pop, text="Select Exam:", font=("Inter", 12)).pack(anchor="w", padx=75)
        
        self.exam_dropdown = ctk.CTkOptionMenu(pop, values=exams, width=250, fg_color="#374151")
        self.exam_dropdown.pack(pady=5)
        self.exam_dropdown.set(exams[0])

        # ✅ ওয়াটারমার্ক সেটিংস বাটন
        watermark_btn = ctk.CTkButton(
            pop,
            text="⚙️ Watermark Settings",
            command=self.watermark_settings_popup,
            fg_color="#8B5CF6",
            hover_color="#7C3AED",
            width=200,
            height=35
        )
        watermark_btn.pack(pady=10)

        def start_print():
            s_id = sid_input.get()
            ex_name = self.exam_dropdown.get()
            
            if not s_id or ex_name == "No Exam Found":
                messagebox.showwarning("Warning", "Please select valid Student ID and Exam")
                return
                
            pop.destroy()
            
            # ওয়াটারমার্ক সেটিংস সহ PDF জেনারেট
            watermark_text = getattr(self, 'watermark_text', 'Zayaanify')
            watermark_enabled = getattr(self, 'watermark_enabled', True)
            self.generate_marksheet_pdf(s_id, ex_name, watermark_text, watermark_enabled)

        ctk.CTkButton(pop, text="Generate Marksheet", fg_color="#E11D48", command=start_print).pack(pady=20)
        
    def watermark_settings_popup(self):
        """ওয়াটারমার্ক সেটিংস পপআপ - আপডেটেড ভার্সন"""
        popup = ctk.CTkToplevel(self)
        popup.title("⚙️ Watermark Settings")
        popup.geometry("450x400")
        popup.resizable(False, False)
        
        # সেন্টার পজিশন
        popup.update_idletasks()
        x = (popup.winfo_screenwidth() // 2) - (450 // 2)
        y = (popup.winfo_screenheight() // 2) - (400 // 2)
        popup.geometry(f"+{x}+{y}")
        
        popup.grab_set()
        popup.focus_set()
        
        # হেডার
        header_frame = ctk.CTkFrame(popup, fg_color="#1E40AF", height=50, corner_radius=0)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)
        
        ctk.CTkLabel(
            header_frame,
            text="⚙️ Watermark Settings",
            font=("Inter", 18, "bold"),
            text_color="white"
        ).pack(pady=10)
        
        # মেইন ফ্রেম - স্ক্রলযোগ্য
        main_frame = ctk.CTkScrollableFrame(popup, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # ========== ওয়াটারমার্ক সেটিংস ==========
        
        # ওয়াটারমার্ক অন/অফ
        watermark_card = ctk.CTkFrame(main_frame, fg_color=("gray95", "#1E293B"), corner_radius=10)
        watermark_card.pack(fill="x", pady=(0, 15))
        
        card_header = ctk.CTkFrame(watermark_card, fg_color="transparent")
        card_header.pack(fill="x", padx=15, pady=(10, 5))
        
        ctk.CTkLabel(
            card_header,
            text="🔹 General Settings",
            font=("Inter", 14, "bold"),
            text_color=("#1E40AF", "#60A5FA")
        ).pack(anchor="w")
        
        content_frame = ctk.CTkFrame(watermark_card, fg_color="transparent")
        content_frame.pack(fill="x", padx=15, pady=(0, 15))
        
        self.watermark_var = ctk.BooleanVar(value=getattr(self, 'watermark_enabled', True))
        watermark_switch = ctk.CTkSwitch(
            content_frame,
            text="Enable Watermark on PDF exports",
            variable=self.watermark_var,
            onvalue=True,
            offvalue=False,
            font=("Inter", 12),
            progress_color="#3B82F6"
        )
        watermark_switch.pack(anchor="w", pady=5)
        
        ctk.CTkLabel(
            content_frame,
            text="When enabled, all generated PDFs will include a watermark",
            font=("Inter", 10),
            text_color=("gray50", "gray40")
        ).pack(anchor="w")
        
        # ========== টেক্সট সেটিংস ==========
        text_card = ctk.CTkFrame(main_frame, fg_color=("gray95", "#1E293B"), corner_radius=10)
        text_card.pack(fill="x", pady=(0, 15))
        
        card_header2 = ctk.CTkFrame(text_card, fg_color="transparent")
        card_header2.pack(fill="x", padx=15, pady=(10, 5))
        
        ctk.CTkLabel(
            card_header2,
            text="🔹 Text Settings",
            font=("Inter", 14, "bold"),
            text_color=("#1E40AF", "#60A5FA")
        ).pack(anchor="w")
        
        content_frame2 = ctk.CTkFrame(text_card, fg_color="transparent")
        content_frame2.pack(fill="x", padx=15, pady=(0, 15))
        
        ctk.CTkLabel(
            content_frame2,
            text="Watermark Text:",
            font=("Inter", 12),
            anchor="w"
        ).pack(anchor="w", pady=(0, 5))
        
        self.watermark_text_var = ctk.StringVar(value=getattr(self, 'watermark_text', 'Zayaanify'))
        watermark_entry = ctk.CTkEntry(
            content_frame2,
            textvariable=self.watermark_text_var,
            placeholder_text="Enter watermark text",
            height=38,
            font=("Inter", 12),
            fg_color=("white", "#2D2D2D"),
            border_color=("#E5E7EB", "#404040")
        )
        watermark_entry.pack(fill="x", pady=5)
        
        ctk.CTkLabel(
            content_frame2,
            text="This text will appear as watermark on all PDF pages",
            font=("Inter", 10),
            text_color=("gray50", "gray40")
        ).pack(anchor="w")
        
        # ========== স্বচ্ছতা সেটিংস ==========
        opacity_card = ctk.CTkFrame(main_frame, fg_color=("gray95", "#1E293B"), corner_radius=10)
        opacity_card.pack(fill="x", pady=(0, 15))
        
        card_header3 = ctk.CTkFrame(opacity_card, fg_color="transparent")
        card_header3.pack(fill="x", padx=15, pady=(10, 5))
        
        ctk.CTkLabel(
            card_header3,
            text="🔹 Opacity Settings",
            font=("Inter", 14, "bold"),
            text_color=("#1E40AF", "#60A5FA")
        ).pack(anchor="w")
        
        content_frame3 = ctk.CTkFrame(opacity_card, fg_color="transparent")
        content_frame3.pack(fill="x", padx=15, pady=(0, 15))
        
        opacity_value_frame = ctk.CTkFrame(content_frame3, fg_color="transparent")
        opacity_value_frame.pack(fill="x")
        
        ctk.CTkLabel(
            opacity_value_frame,
            text="Opacity Level:",
            font=("Inter", 12),
            anchor="w"
        ).pack(side="left")
        
        self.watermark_opacity_var = ctk.DoubleVar(value=getattr(self, 'watermark_opacity', 0.3) * 100)
        opacity_label = ctk.CTkLabel(
            opacity_value_frame,
            text=f"{int(self.watermark_opacity_var.get())}%",
            font=("Inter", 12, "bold"),
            text_color="#3B82F6"
        )
        opacity_label.pack(side="right")
        
        opacity_slider = ctk.CTkSlider(
            content_frame3,
            from_=0,
            to=100,
            variable=self.watermark_opacity_var,
            number_of_steps=100,
            command=lambda v: opacity_label.configure(text=f"{int(float(v))}%")
        )
        opacity_slider.pack(fill="x", pady=10)
        
        ctk.CTkLabel(
            content_frame3,
            text="Lower opacity = lighter watermark | Higher opacity = darker watermark",
            font=("Inter", 10),
            text_color=("gray50", "gray40")
        ).pack(anchor="w")
        
        # ========== প্রিভিউ সেকশন ==========
        preview_card = ctk.CTkFrame(main_frame, fg_color=("gray95", "#1E293B"), corner_radius=10)
        preview_card.pack(fill="x", pady=(0, 15))
        
        card_header4 = ctk.CTkFrame(preview_card, fg_color="transparent")
        card_header4.pack(fill="x", padx=15, pady=(10, 5))
        
        ctk.CTkLabel(
            card_header4,
            text="🔹 Preview",
            font=("Inter", 14, "bold"),
            text_color=("#1E40AF", "#60A5FA")
        ).pack(anchor="w")
        
        content_frame4 = ctk.CTkFrame(preview_card, fg_color="transparent")
        content_frame4.pack(fill="x", padx=15, pady=(0, 15))
        
        preview_box = ctk.CTkFrame(content_frame4, fg_color=("white", "#0F172A"), height=60, corner_radius=8)
        preview_box.pack(fill="x")
        preview_box.pack_propagate(False)
        
        preview_text = self.watermark_text_var.get() or "Zayaanify"
        preview_opacity = int(self.watermark_opacity_var.get()) / 100
        
        preview_label = ctk.CTkLabel(
            preview_box,
            text=preview_text,
            font=("Inter", 20, "bold"),
            text_color=("gray70", "gray30")
        )
        preview_label.pack(expand=True)
        
        # প্রিভিউ আপডেট ফাংশন
        def update_preview(*args):
            preview_text = self.watermark_text_var.get() or "Zayaanify"
            preview_opacity = int(self.watermark_opacity_var.get()) / 100
            preview_label.configure(text=preview_text)
        
        self.watermark_text_var.trace_add('write', update_preview)
        
        # ========== বাটন সেকশন ==========
        button_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        button_frame.pack(fill="x", pady=10)
        
        # সেভ বাটন
        def save_settings():
            # সেটিংস সংরক্ষণ
            self.watermark_enabled = self.watermark_var.get()
            self.watermark_text = self.watermark_text_var.get() or "Zayaanify"
            self.watermark_opacity = self.watermark_opacity_var.get() / 100
            messagebox.showinfo("✅ Success", "Watermark settings saved successfully!\n\nThese settings will be applied to all new PDF exports.")
            popup.destroy()
        
        save_btn = ctk.CTkButton(
            button_frame,
            text="💾 Save Settings",
            command=save_settings,
            width=130,
            height=38,
            fg_color="#10B981",
            hover_color="#059669",
            corner_radius=8,
            font=("Inter", 12, "bold")
        )
        save_btn.pack(side="left", padx=(0, 10))
        
        # প্রিভিউ বাটন
        def preview_watermark():
            text = self.watermark_text_var.get() or "Zayaanify"
            opacity = self.watermark_opacity_var.get() / 100
            enabled = self.watermark_var.get()
            
            status = "ENABLED" if enabled else "DISABLED"
            msg = f"📄 Watermark Settings:\n\n"
            msg += f"Status: {status}\n"
            msg += f"Text: '{text}'\n"
            msg += f"Opacity: {int(opacity*100)}%\n\n"
            msg += f"This is how your watermark will appear on PDFs."
            
            messagebox.showinfo("👁️ Preview", msg)
        
        preview_btn = ctk.CTkButton(
            button_frame,
            text="👁️ Preview",
            command=preview_watermark,
            width=100,
            height=38,
            fg_color="#8B5CF6",
            hover_color="#7C3AED",
            corner_radius=8,
            font=("Inter", 12, "bold")
        )
        preview_btn.pack(side="left", padx=(0, 10))
        
        # ক্লোজ বাটন
        close_btn = ctk.CTkButton(
            button_frame,
            text="✖ Cancel",
            command=popup.destroy,
            width=100,
            height=38,
            fg_color="#EF4444",
            hover_color="#DC2626",
            corner_radius=8,
            font=("Inter", 12, "bold")
        )
        close_btn.pack(side="right")
        
    def add_watermark_to_pdf(self, canvas, doc):
        """সব PDF-এ ওয়াটারমার্ক যোগ করার জন্য কমন ফাংশন"""
        try:
            from reportlab.lib.units import inch
        except ImportError:
            return
            
        if hasattr(self, 'watermark_enabled') and self.watermark_enabled:
            canvas.saveState()
            canvas.setFont('Helvetica', 60)
            opacity = getattr(self, 'watermark_opacity', 0.3)
            canvas.setFillColorRGB(0.8, 0.8, 0.8, alpha=opacity)
            canvas.translate(4.2*inch, 5.5*inch)
            canvas.rotate(45)
            text = getattr(self, 'watermark_text', 'Zayaanify')
            canvas.drawCentredString(0, 0, text)
            canvas.restoreState()

    def load_exam_data(self):
        """টেবিলে ডাটা লোড করুন - সাজানো অবস্থায়"""
        sid = self.search_sid.get().strip()
        
        # ১. আগে টেবিলের পুরানো সব তথ্য মুছে ফেলা
        for row in self.result_tree.get_children(): 
            self.result_tree.delete(row)
            
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            
            # ২. ডাটাবেজ থেকে ৬টি নির্দিষ্ট কলাম সিলেক্ট করা - ORDER BY যোগ করা হয়েছে
            if sid:
                query = """
                    SELECT student_id, exam_name, subject_name, marks_obtained, grade, gpa 
                    FROM marks 
                    WHERE student_id=? 
                    ORDER BY student_id, exam_name, subject_name
                """
                res = conn.execute(query, (sid,)).fetchall()
            else:
                query = """
                    SELECT student_id, exam_name, subject_name, marks_obtained, grade, gpa 
                    FROM marks 
                    ORDER BY student_id, exam_name, subject_name
                """
                res = conn.execute(query).fetchall()
            
            conn.close()
            
            # ৩. প্রাপ্ত ডাটাগুলো টেবিলে লুপ চালিয়ে ইনসার্ট করা
            if res:
                # ডাটা দেখানোর আগে কিছু কসমেটিক চেঞ্জ
                for r in res:
                    # গ্রেড অনুযায়ী ট্যাগ যোগ করা যেতে পারে (ঐচ্ছিক)
                    grade = r[4]
                    if grade == 'F':
                        tags = ('fail',)
                    elif grade in ['A+', 'A', 'A-']:
                        tags = ('excellent',)
                    elif grade in ['B', 'C']:
                        tags = ('average',)
                    elif grade == 'D':
                        tags = ('poor',)
                    else:
                        tags = ()
                    
                    self.result_tree.insert("", "end", values=r, tags=tags)
                
                # ট্যাগ কনফিগার করুন (ঐচ্ছিক)
                self.result_tree.tag_configure('fail', background='#fee2e2', foreground='#b91c1c')
                self.result_tree.tag_configure('excellent', background='#dcfce7', foreground='#166534')
                self.result_tree.tag_configure('average', background='#fef9c3', foreground='#854d0e')
                self.result_tree.tag_configure('poor', background='#fed7aa', foreground='#9a3412')
            else:
                # কোন ডাটা নেই
                self.result_tree.insert("", "end", values=("No data found", "", "", "", "", ""))
                print("No data found in database.")
                
        except Exception as e: 
            messagebox.showerror("Data Load Error", f"Unable to display data in table. Error: {e}")

    def print_marksheet_logic(self):
        selected = self.result_tree.selection()
        if selected:
            s_id = self.result_tree.item(selected[0])['values'][0]
            # সিলেক্ট করা রো থেকে পরীক্ষার নাম নেওয়া
            exam_name = self.result_tree.item(selected[0])['values'][1]
            self.generate_marksheet_pdf(s_id, exam_name)
        else:
            from tkinter import messagebox
            messagebox.showwarning("Selection", "Please select a student from the table first!")
        
    def generate_marksheet_pdf(self, student_id, selected_exam, watermark_text="Zayaanify", show_watermark=True):
        """মার্কশিট পিডিএফ জেনারেট করুন - ওয়াটারমার্ক সহ"""
        # প্রয়োজনীয় লাইব্রেরি ইমপোর্ট
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib import colors
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.pdfgen import canvas
            from reportlab.lib.units import inch
        except ImportError:
            messagebox.showerror("Library Missing", "দয়া করে টার্মিনালে 'pip install reportlab' লিখে লাইব্রেরিটি ইনস্টল করুন।")
            return

        import os
        import sqlite3
        
        # ওয়াটারমার্ক সহ কাস্টম Canvas ক্লাস
        class WatermarkCanvas(canvas.Canvas):
            def __init__(self, *args, **kwargs):
                self.watermark_text = kwargs.pop('watermark_text', 'Zayaanify')
                self.show_watermark = kwargs.pop('show_watermark', True)
                canvas.Canvas.__init__(self, *args, **kwargs)
            
            def showPage(self):
                if self.show_watermark:
                    self.saveState()
                    self.setFont('Helvetica', 60)
                    self.setFillColorRGB(0.8, 0.8, 0.8, alpha=0.3)  # হালকা ধূসর, 30% opacity
                    self.saveState()
                    self.translate(4.2*inch, 5.5*inch)
                    self.rotate(45)
                    self.drawCentredString(0, 0, self.watermark_text)
                    self.restoreState()
                canvas.Canvas.showPage(self)
        
        # ২. ফাইল তৈরির প্রস্তুতি - কাস্টম Canvas ব্যবহার করে
        filename = os.path.join(get_reports_dir(), f"Marksheet_{student_id}_{selected_exam.replace(' ', '_').replace('/', '_')}.pdf")
        doc = SimpleDocTemplate(filename, pagesize=A4)
        
        # কাস্টম Canvas ফাংশন
        def watermark_canvas_generator(canvas, doc):
            if show_watermark:
                canvas.saveState()
                canvas.setFont('Helvetica', 60)
                canvas.setFillColorRGB(0.8, 0.8, 0.8, alpha=0.3)  # হালকা ধূসর, 30% opacity
                canvas.translate(4.2*inch, 5.5*inch)
                canvas.rotate(45)
                canvas.drawCentredString(0, 0, watermark_text)
                canvas.restoreState()

        # ১. ডাটাবেজ থেকে তথ্য সংগ্রহ
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            
            # আপনার settings ফাংশন অনুযায়ী school_info টেবিল থেকে ডাটা নেওয়া
            branding = conn.execute("SELECT name, address FROM school_info WHERE id=1").fetchone()
            coaching_name = branding[0] if branding and branding[0] else "Zayaanify ERP"
            coaching_address = branding[1] if branding and branding[1] else ""

            # স্টুডেন্ট প্রোফাইল
            student = conn.execute("SELECT name, class FROM students WHERE id=?", (student_id,)).fetchone()
            
            # রেজাল্ট ডাটা - ORDER BY subject_name যোগ করা হয়েছে
            marks_data = conn.execute("""
                SELECT subject_name, marks_obtained, grade, gpa 
                FROM marks 
                WHERE student_id=? AND exam_name=?
                ORDER BY subject_name
            """, (student_id, selected_exam)).fetchall()
            
            conn.close()
        except Exception as e:
            messagebox.showerror("Database Error", f"ডাটাবেজ থেকে তথ্য নিতে সমস্যা হয়েছে: {e}")
            return

        # যদি ডাটা না পাওয়া যায়
        if not student:
            messagebox.showerror("Error", "এই আইডির কোনো ছাত্র পাওয়া যায়নি!")
            return
        if not marks_data:
            messagebox.showerror("Error", f"'{selected_exam}' পরীক্ষার কোনো নম্বর পাওয়া যায়নি!")
            return

        # ২. ফাইল তৈরির প্রস্তুতি
        filename = os.path.join(get_reports_dir(), f"Marksheet_{student_id}_{selected_exam.replace(' ', '_').replace('/', '_')}.pdf")
        doc = SimpleDocTemplate(filename, pagesize=A4)
        elements = []
        styles = getSampleStyleSheet()

        # কাস্টম স্টাইল
        title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], fontSize=26, textColor="#1E40AF", alignment=1)
        addr_style = ParagraphStyle('AddrStyle', fontSize=10, alignment=1, spaceAfter=20)
        info_style = ParagraphStyle('InfoStyle', fontSize=12, leading=15)

        # ৩. হেডার - কোচিংয়ের নাম ও ঠিকানা
        elements.append(Paragraph(coaching_name, title_style))
        if coaching_address:
            elements.append(Paragraph(coaching_address, addr_style))
        
        elements.append(Paragraph(f"<u>Academic Progress Report: {selected_exam}</u>", styles['Heading2']))
        elements.append(Spacer(1, 15))

        # ৪. স্টুডেন্ট ইনফরমেশন
        elements.append(Paragraph(f"<b>Student Name:</b> {student[0]}", info_style))
        elements.append(Paragraph(f"<b>Student ID:</b> {student_id} &nbsp;&nbsp;&nbsp; <b>Class:</b> {student[1]}", info_style))
        elements.append(Spacer(1, 25))

        # ৫. রেজাল্ট টেবিল তৈরি
        data = [["Subject Name", "Marks Obtained", "Grade", "GPA"]] 
        total_marks = 0
        total_gpa_sum = 0
        for row in marks_data:
            data.append(list(row))
            total_marks += row[1]
            total_gpa_sum += row[3]

        avg_gpa = round(total_gpa_sum / len(marks_data), 2)

        t = Table(data, colWidths=[220, 100, 80, 80])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#1E40AF")),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 12),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 10),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor("#F3F4F6")),
        ]))
        elements.append(t)
        elements.append(Spacer(1, 20))

        # ৬. টোটাল রেজাল্ট সামারি টেবিল
        summary_data = [
            [f"Total Marks: {total_marks}", f"Average GPA: {avg_gpa}"],
            [f"Status: {'Passed' if avg_gpa >= 1.0 else 'Failed'}", ""]
        ]
        sum_table = Table(summary_data, colWidths=[240, 240])
        sum_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 12),
        ]))
        elements.append(sum_table)

        # ৭. সিগনেচার সেকশন
        elements.append(Spacer(1, 60))
        sig_data = [["_______________________", "_______________________"], ["Teacher's Signature", "Director's Signature"]]
        sig_table = Table(sig_data, colWidths=[240, 240])
        sig_table.setStyle(TableStyle([('ALIGN', (0, 0), (-1, -1), 'CENTER')]))
        elements.append(sig_table)

        # ৮. পিডিএফ জেনারেট এবং ওপেন (ওয়াটারমার্ক সহ)
        try:
            doc.build(elements, onFirstPage=self.add_watermark_to_pdf, onLaterPages=self.add_watermark_to_pdf)
            if os.path.exists(filename):
                os.startfile(filename)
        except Exception as e:
            messagebox.showerror("Print Error", f"সমস্যা হয়েছে: {e}")
        
if __name__ == "__main__":
    app = ZayaanifyApp()
    app.mainloop()