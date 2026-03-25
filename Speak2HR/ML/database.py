import sqlite3
import os
from datetime import datetime, timezone
import json

DB_FILE = "speak2hr.db"

def get_db_connection():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            target_role TEXT,
            skills TEXT,
            experience_years INTEGER,
            status TEXT DEFAULT 'active',
            registered_date TEXT,
            last_login TEXT
        )
    ''')
    
    # OTP Table for Password Reset
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS otps (
            email TEXT PRIMARY KEY,
            otp TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    ''')
    
    # Video Sessions (Slots) Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS video_sessions (
            id TEXT PRIMARY KEY,
            hr_id TEXT,
            hr_name TEXT,
            hr_email TEXT,
            candidate_id TEXT,
            candidate_name TEXT,
            candidate_email TEXT,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            duration INTEGER,
            status TEXT DEFAULT 'available',
            video_link TEXT,
            created_at TEXT
        )
    ''')

    # Activity Logs
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS activity_logs (
            id TEXT PRIMARY KEY,
            user_id TEXT,
            action TEXT,
            timestamp TEXT
        )
    ''')
    
    # Interview Scores
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS evaluations (
            id TEXT PRIMARY KEY,
            candidate_id TEXT,
            hr_id TEXT,
            score REAL,
            feedback TEXT,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        )
    ''')
    
    # Assessments
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS assessments (
            assessment_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            total_questions INTEGER,
            correct_answers INTEGER,
            score_percentage REAL,
            category_breakdown TEXT,
            date TEXT NOT NULL
        )
    ''')
    
    # Check if we need to seed an admin user
    cursor.execute("SELECT COUNT(*) as count FROM users WHERE email = 'admin@company.com'")
    if cursor.fetchone()['count'] == 0:
        cursor.execute('''
            INSERT INTO users (id, name, email, password, role, status, registered_date, last_login)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            'admin-1', 'Admin User', 'admin@company.com', 'admin123', 'admin', 'active',
            datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat()
        ))
        
    conn.commit()
    conn.close()

# Helper function to seed test users if they don't exist
def seed_test_users():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Check if HR exists
    cursor.execute("SELECT COUNT(*) FROM users WHERE role='hr'")
    if cursor.fetchone()[0] == 0:
        cursor.execute('''
            INSERT INTO users (id, name, email, password, role, status, registered_date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', ("hr_1", "HR Admin", "hr@speak2hr.com", "password123", "hr", "approved", datetime.now(timezone.utc).isoformat()))

    # Check if Candidate exists
    cursor.execute("SELECT COUNT(*) FROM users WHERE role='candidate'")
    if cursor.fetchone()[0] == 0:
        cursor.execute('''
            INSERT INTO users (id, name, email, password, role, target_role, skills, experience_years, status, registered_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', ("cand_1", "Test Candidate", "candidate@speak2hr.com", "password123", "candidate", "Software Engineer", json.dumps(["Python", "React"]), 3, "active", datetime.now(timezone.utc).isoformat()))

    conn.commit()
    conn.close()

if __name__ == "__main__":
    init_db()
    seed_test_users()
    print("Database initialized successfully.")
