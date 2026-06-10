import sqlite3
import os
import sys

def get_db_path():
    """Find database path"""
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.dirname(sys.executable), "zayaanify.db")
    else:
        if os.path.exists("zayaanify.db"):
            return "zayaanify.db"
        elif os.path.exists("../zayaanify.db"):
            return "../zayaanify.db"
        else:
            return "zayaanify.db"

def update_staff_table():
    """Update staff table with new columns"""
    db_path = get_db_path()
    print(f"[DB] Looking for database: {db_path}")
    
    if not os.path.exists(db_path):
        print(f"[ERROR] Database file not found: {db_path}")
        print("Please make sure you are in the correct directory.")
        return False
    
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Check existing columns
        cursor.execute("PRAGMA table_info(staff)")
        columns = [col[1] for col in cursor.fetchall()]
        print(f"[INFO] Current columns: {columns}")
        
        # New columns to add
        new_columns = {
            'subject': 'TEXT',
            'phone': 'TEXT',
            'salary_type': 'TEXT DEFAULT "Monthly"',
            'per_class_rate': 'REAL DEFAULT 0'
        }
        
        added_count = 0
        for col_name, col_type in new_columns.items():
            if col_name not in columns:
                print(f"[ADD] Adding column: {col_name} {col_type}")
                cursor.execute(f"ALTER TABLE staff ADD COLUMN {col_name} {col_type}")
                added_count += 1
        
        if added_count == 0:
            print("[OK] All columns already exist.")
        
        conn.commit()
        
        # Update NULL values
        cursor.execute("SELECT COUNT(*) FROM staff")
        total_staff = cursor.fetchone()[0]
        print(f"[INFO] Total staff: {total_staff}")
        
        if total_staff > 0:
            cursor.execute("UPDATE staff SET subject = 'General' WHERE subject IS NULL")
            cursor.execute("UPDATE staff SET phone = 'N/A' WHERE phone IS NULL")
            cursor.execute("UPDATE staff SET salary_type = 'Monthly' WHERE salary_type IS NULL")
            cursor.execute("UPDATE staff SET per_class_rate = 0 WHERE per_class_rate IS NULL")
            conn.commit()
            print("[OK] Default values set")
        
        conn.close()
        print("[SUCCESS] Staff table updated successfully!")
        return True
        
    except Exception as e:
        print(f"[ERROR] {e}")
        return False

def create_teacher_attendance_table():
    """Create teacher attendance table"""
    db_path = get_db_path()
    
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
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
        
        conn.commit()
        conn.close()
        print("[SUCCESS] Teacher attendance table created!")
        return True
        
    except Exception as e:
        print(f"[ERROR] Failed to create table: {e}")
        return False

def verify_data():
    """Verify the updated data"""
    db_path = get_db_path()
    
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Check columns
        cursor.execute("PRAGMA table_info(staff)")
        columns = [col[1] for col in cursor.fetchall()]
        
        print("\n" + "-"*50)
        print("STAFF TABLE INFORMATION:")
        print(f"Columns: {columns}")
        
        # Show sample data
        cursor.execute("SELECT id, name, role, subject, phone FROM staff LIMIT 5")
        rows = cursor.fetchall()
        
        if rows:
            print("\nFirst 5 staff members:")
            for row in rows:
                print(f"  ID: {row[0]}, Name: {row[1]}, Role: {row[2]}, Subject: {row[3]}, Phone: {row[4]}")
        else:
            print("[WARN] No staff data found")
        
        # Check teacher_attendance table
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='teacher_attendance'")
        if cursor.fetchone():
            print("\n[OK] teacher_attendance table exists")
        else:
            print("\n[WARN] teacher_attendance table not found")
        
        conn.close()
        
    except Exception as e:
        print(f"[ERROR] Verification failed: {e}")

if __name__ == "__main__":
    print("="*60)
    print("ZAYAANIFY DATABASE UPDATE TOOL")
    print("="*60)
    
    # Show current directory
    current_dir = os.getcwd()
    print(f"Current directory: {current_dir}")
    
    # Check database file
    db_path = get_db_path()
    if os.path.exists(db_path):
        print(f"[OK] Database found: {db_path}")
    else:
        print(f"[WARN] Database not found at: {db_path}")
        response = input("Continue anyway? (y/n): ")
        if response.lower() != 'y':
            sys.exit()
    
    print("\n" + "-"*50)
    print("Updating staff table...")
    print("-"*50)
    if update_staff_table():
        print("\n" + "-"*50)
        print("Creating teacher attendance table...")
        print("-"*50)
        create_teacher_attendance_table()
        
        print("\n" + "-"*50)
        print("Verifying updates...")
        print("-"*50)
        verify_data()
        
        print("\n" + "="*60)
        print("ALL TASKS COMPLETED SUCCESSFULLY!")
        print("="*60)
    else:
        print("\n" + "="*60)
        print("[ERROR] UPDATE FAILED!")
        print("="*60)
    
    input("\nPress Enter to continue...")