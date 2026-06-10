import sqlite3
import os
import sys

def get_db_path():
    """Find database path"""
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.dirname(sys.executable), "zayaanify.db")
    else:
        # Check current directory
        if os.path.exists("zayaanify.db"):
            return "zayaanify.db"
        # Check parent directory
        elif os.path.exists("../zayaanify.db"):
            return "../zayaanify.db"
        else:
            return "zayaanify.db"

def update_finance_tables():
    """Update database with finance category columns"""
    db_path = get_db_path()
    
    print("="*60)
    print("ZAYAANIFY FINANCE CATEGORIES UPDATE")
    print("="*60)
    print(f"Database path: {db_path}")
    print("-"*60)
    
    if not os.path.exists(db_path):
        print("[ERROR] Database file not found: " + db_path)
        print("Please make sure you are in the correct directory.")
        return False
    
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        print("\n[1] Adding category column to finance table...")
        try:
            cursor.execute("ALTER TABLE finance ADD COLUMN category TEXT DEFAULT 'Fee'")
            print("    [OK] category column added to finance table")
        except sqlite3.OperationalError as e:
            if "duplicate" in str(e).lower() or "already exists" in str(e).lower():
                print("    [INFO] category column already exists in finance table")
            else:
                print(f"    [ERROR] {e}")
        
        print("\n[2] Adding category column to other_expenses table...")
        try:
            cursor.execute("ALTER TABLE other_expenses ADD COLUMN category TEXT DEFAULT 'General'")
            print("    [OK] category column added to other_expenses table")
        except sqlite3.OperationalError as e:
            if "duplicate" in str(e).lower() or "already exists" in str(e).lower():
                print("    [INFO] category column already exists in other_expenses table")
            else:
                print(f"    [ERROR] {e}")
        
        print("\n[3] Creating expense_categories table...")
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS expense_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE,
                description TEXT,
                color TEXT DEFAULT '#3B82F6',
                icon TEXT DEFAULT '💰',
                is_active INTEGER DEFAULT 1
            )
        """)
        print("    [OK] expense_categories table created/verified")
        
        print("\n[4] Inserting default categories...")
        default_categories = [
            ('Salary', 'Staff salaries and payments', '#10B981', '👥'),
            ('Fee', 'Student fee collections', '#3B82F6', '💰'),
            ('Stationary', 'Books, pens, papers etc.', '#F59E0B', '📚'),
            ('Electricity', 'Electricity bills', '#EF4444', '⚡'),
            ('Rent', 'Office/classroom rent', '#8B5CF6', '🏢'),
            ('Maintenance', 'Repairs and maintenance', '#EC4899', '🔧'),
            ('Marketing', 'Advertising and promotion', '#14B8A6', '📢'),
            ('Miscellaneous', 'Other expenses', '#6B7280', '📦')
        ]
        
        added_count = 0
        for cat in default_categories:
            try:
                cursor.execute("""
                    INSERT INTO expense_categories (name, description, color, icon)
                    VALUES (?, ?, ?, ?)
                """, cat)
                added_count += 1
                print(f"    [+] Added: {cat[0]}")
            except sqlite3.IntegrityError:
                print(f"    [=] Already exists: {cat[0]}")
        
        if added_count > 0:
            print(f"    [OK] {added_count} new categories added")
        else:
            print("    [INFO] No new categories added (all already exist)")
        
        conn.commit()
        
        # Verify the changes
        print("\n[5] Verifying changes...")
        
        # Check finance table columns
        cursor.execute("PRAGMA table_info(finance)")
        finance_columns = [col[1] for col in cursor.fetchall()]
        print(f"    Finance table columns: {finance_columns}")
        
        # Check other_expenses table columns
        cursor.execute("PRAGMA table_info(other_expenses)")
        other_columns = [col[1] for col in cursor.fetchall()]
        print(f"    Other_expenses table columns: {other_columns}")
        
        # Count categories
        cursor.execute("SELECT COUNT(*) FROM expense_categories")
        cat_count = cursor.fetchone()[0]
        print(f"    Total categories: {cat_count}")
        
        # Show all categories
        cursor.execute("SELECT name, icon, color FROM expense_categories")
        categories = cursor.fetchall()
        print("\n    Categories list:")
        for cat in categories:
            print(f"      {cat[1]} {cat[0]} - {cat[2]}")
        
        conn.close()
        
        print("\n" + "="*60)
        print("DATABASE UPDATE COMPLETED SUCCESSFULLY!")
        print("="*60)
        return True
        
    except Exception as e:
        print(f"\n[ERROR] {e}")
        return False

if __name__ == "__main__":
    update_finance_tables()
    input("\nPress Enter to exit...")