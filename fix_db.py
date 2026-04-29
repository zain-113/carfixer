import sqlite3
import os

db_path = 'db.sqlite3'
if os.path.exists(db_path):
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        print("Checking for 'expertise' column...")
        cursor.execute("PRAGMA table_info(frontend_workshopprofile)")
        columns = [column[1] for column in cursor.fetchall()]
        
        if 'expertise' not in columns:
            print("Adding 'expertise' column...")
            cursor.execute("ALTER TABLE frontend_workshopprofile ADD COLUMN expertise VARCHAR(255)")
            conn.commit()
            print("Column added successfully!")
        else:
            print("Column 'expertise' already exists.")
        conn.close()
    except Exception as e:
        print(f"Error: {e}")
else:
    print(f"Database not found at {db_path}")
