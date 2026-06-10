import sqlite3
import os
import sys
from datetime import datetime

def get_db_path():
    """Find database path"""
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.dirname(sys.executable), "zayaanify.db")
    else:
        return "zayaanify.db"

def update_database():
    """Update database with salary tracking columns"""
    db_path = get_db_path()
    print("="*60)
    print("ZAYAANIFY SALARY SYSTEM UPDATE")
    print("="*60)
    print(f"Database: {db_path}")
    print("-"*60)
    
    if not os.path.exists(db_path):
        print("[ERROR] Database file not found!")
        return False
    
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # 1. Add due_salary column to staff table
        print("\n[1] Adding due_salary column to staff table...")
        try:
            cursor.execute("ALTER TABLE staff ADD COLUMN due_salary REAL DEFAULT 0")
            print("    -> SUCCESS: due_salary column added")
        except sqlite3.OperationalError as e:
            if "duplicate column" in str(e).lower() or "already exists" in str(e).lower():
                print("    -> INFO: due_salary column already exists")
            else:
                print(f"    -> ERROR: {e}")
        
        # 2. Create monthly_salary_summary table
        print("\n[2] Creating monthly_salary_summary table...")
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS monthly_salary_summary (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                teacher_id TEXT,
                month TEXT,
                year INTEGER,
                total_classes INTEGER DEFAULT 0,
                per_class_rate REAL DEFAULT 0,
                class_amount REAL DEFAULT 0,
                monthly_salary REAL DEFAULT 0,
                total_salary REAL DEFAULT 0,
                paid_amount REAL DEFAULT 0,
                due_amount REAL DEFAULT 0,
                status TEXT DEFAULT 'Pending',
                last_updated TEXT,
                FOREIGN KEY (teacher_id) REFERENCES staff(id),
                UNIQUE(teacher_id, month, year)
            )
        """)
        print("    -> SUCCESS: monthly_salary_summary table created/verified")
        
        # 3. Check teacher_attendance table columns
        print("\n[3] Checking teacher_attendance table...")
        cursor.execute("PRAGMA table_info(teacher_attendance)")
        columns = [col[1] for col in cursor.fetchall()]
        print(f"    -> Current columns: {columns}")
        
        # Add is_paid column if not exists
        if 'is_paid' not in columns:
            print("    -> Adding is_paid column...")
            try:
                cursor.execute("ALTER TABLE teacher_attendance ADD COLUMN is_paid INTEGER DEFAULT 0")
                print("    -> SUCCESS: is_paid column added")
            except Exception as e:
                print(f"    -> ERROR: {e}")
        else:
            print("    -> is_paid column already exists")
        
        # Add salary_calculated column if not exists
        if 'salary_calculated' not in columns:
            print("    -> Adding salary_calculated column...")
            try:
                cursor.execute("ALTER TABLE teacher_attendance ADD COLUMN salary_calculated INTEGER DEFAULT 0")
                print("    -> SUCCESS: salary_calculated column added")
            except Exception as e:
                print(f"    -> ERROR: {e}")
        else:
            print("    -> salary_calculated column already exists")
        
        conn.commit()
        
        # 4. Verify staff table structure
        print("\n[4] Verifying staff table structure...")
        cursor.execute("PRAGMA table_info(staff)")
        staff_columns = [col[1] for col in cursor.fetchall()]
        print(f"    -> Staff table columns: {staff_columns}")
        
        # Count teachers
        cursor.execute("""
            SELECT COUNT(*) FROM staff 
            WHERE role LIKE '%Teacher%' OR role LIKE '%Sir%' OR role LIKE '%Madam%'
        """)
        teacher_count = cursor.fetchone()[0]
        print(f"    -> Total teachers found: {teacher_count}")
        
        conn.close()
        
        print("\n" + "="*60)
        print("DATABASE UPDATE COMPLETED SUCCESSFULLY!")
        print("="*60)
        return True
        
    except Exception as e:
        print(f"\n[ERROR] Database update failed: {e}")
        return False

def verify_tables():
    """Verify all tables are created properly"""
    db_path = get_db_path()
    
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        print("\n" + "="*60)
        print("VERIFICATION")
        print("="*60)
        
        # List all tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = cursor.fetchall()
        print("\nExisting tables:")
        for table in tables:
            print(f"  - {table[0]}")
        
        # Check monthly_salary_summary table structure
        print("\nmonthly_salary_summary table columns:")
        cursor.execute("PRAGMA table_info(monthly_salary_summary)")
        summary_columns = cursor.fetchall()
        if summary_columns:
            for col in summary_columns:
                print(f"  - {col[1]} ({col[2]})")
        else:
            print("  Table not found or empty")
        
        conn.close()
        
    except Exception as e:
        print(f"Verification error: {e}")

if __name__ == "__main__":
    if update_database():
        verify_tables()
    input("\nPress Enter to exit...")