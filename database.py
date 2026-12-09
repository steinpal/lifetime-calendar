import sqlite3
import json
from pathlib import Path

# Define the database location
PROJECT_DIR = Path(__file__).parent
DATA_DIR = PROJECT_DIR / "data"
DB_PATH = DATA_DIR / "lifetime.db"


def get_connection():
    """Open a connection to the SQLite database."""

    DATA_DIR.mkdir(exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    # Enforce relationships between tables
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


def initialize_database():
    """Create the initial database tables."""

    conn = get_connection()

    try:
        with conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS clubs (
                    club_id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    favorite TEXT NOT NULL,
                    calendar_filename TEXT NOT NULL
                )
            """)
        
            conn.execute("""
                CREATE TABLE IF NOT EXISTS classes (
                    class_id INTEGER PRIMARY KEY,
                    club_id INTEGER NOT NULL,
                    class_date TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    duration_minutes INTEGER NOT NULL
                        CHECK (duration_minutes > 0),
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    instructor TEXT,

                    reservation_status TEXT NOT NULL
                        DEFAULT 'UNKNOWN'
                        CHECK (reservation_status IN (
                            'AVAILABLE',
                            'WAITLIST',
                            'NOT_OPEN',
                            'UNKNOWN'
                        )),

                    schedule_status TEXT NOT NULL
                        DEFAULT 'ACTIVE'
                        CHECK (schedule_status IN (
                            'ACTIVE',
                            'MISSING',
                            'CANCELLED'
                        )),

                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    last_modified TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 0,
                    missing_count INTEGER NOT NULL DEFAULT 0,

                    FOREIGN KEY (club_id)
                        REFERENCES clubs (club_id),

                    UNIQUE (
                        club_id,
                        class_date,
                        start_time,
                        name
                    )
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS availability (
                    observation_id INTEGER PRIMARY KEY,
                    class_id INTEGER NOT NULL,
                    observed_at TEXT NOT NULL,

                    reservation_status TEXT NOT NULL
                        CHECK (reservation_status IN (
                            'AVAILABLE',
                            'WAITLIST',
                            'NOT_OPEN',
                            'UNKNOWN'
                        )),

                    FOREIGN KEY (class_id)
                        REFERENCES classes (class_id),

                    UNIQUE (class_id, observed_at)
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_availability_observed_at
                ON availability (observed_at)
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS class_changes (
                    change_id INTEGER PRIMARY KEY,
                    class_id INTEGER NOT NULL,
                    changed_at TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    field_name TEXT NOT NULL,
                    old_value TEXT,
                    new_value TEXT,

                    FOREIGN KEY (class_id)
                        REFERENCES classes (class_id),

                    UNIQUE (
                        class_id,
                        revision,
                        field_name
                    )
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS extraction_runs (
                    run_id INTEGER PRIMARY KEY,
                    club_id INTEGER NOT NULL,
                    target_date TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,

                    status TEXT NOT NULL DEFAULT 'RUNNING'
                        CHECK (status IN (
                            'RUNNING',
                            'SUCCESS',
                            'FAILED'
                        )),

                    runtime_seconds REAL,
                    screen_captures INTEGER NOT NULL DEFAULT 0,
                    scroll_count INTEGER NOT NULL DEFAULT 0,
                    capture_retries INTEGER NOT NULL DEFAULT 0,
                    recovery_count INTEGER NOT NULL DEFAULT 0,

                    total_classes INTEGER,
                    matching_classes INTEGER,
                    new_classes INTEGER,
                    updated_classes INTEGER,
                    missing_classes INTEGER,
                    cancelled_classes INTEGER,

                    error_message TEXT,
                    settings_snapshot TEXT,

                    FOREIGN KEY (club_id)
                        REFERENCES clubs (club_id)
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS attendance (
                    attendance_id INTEGER PRIMARY KEY,
                    class_id INTEGER NOT NULL UNIQUE,

                    reservation_status TEXT NOT NULL
                        DEFAULT 'UNKNOWN'
                        CHECK (reservation_status IN (
                            'RESERVED',
                            'WAITLISTED',
                            'CANCELLED',
                            'NOT_RESERVED',
                            'UNKNOWN'
                        )),

                    attendance_status TEXT NOT NULL
                        DEFAULT 'UNCONFIRMED'
                        CHECK (attendance_status IN (
                            'UNCONFIRMED',
                            'ATTENDED',
                            'MISSED'
                        )),

                    reserved_at TEXT,
                    cancelled_at TEXT,
                    attendance_confirmed_at TEXT,

                    reservation_source TEXT,
                    attendance_source TEXT,

                    reservation_message_id TEXT UNIQUE,
                    attendance_message_id TEXT UNIQUE,

                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    notes TEXT,

                    FOREIGN KEY (class_id)
                        REFERENCES classes (class_id)
                )
            """)

    finally:
        conn.close()

    print("Database initialized successfully.")
    print(f"Database location: {DB_PATH}")


def sync_clubs():
    """Synchronize club records with config.json."""

    config_path = PROJECT_DIR / "config.json"

    with open(config_path, encoding="utf-8") as file:
        config = json.load(file)

    conn = get_connection()

    try:
        with conn:
            for club in config["clubs"]:
                conn.execute("""
                    INSERT INTO clubs (
                        name,
                        favorite,
                        calendar_filename
                    )
                    VALUES (?, ?, ?)
                    ON CONFLICT(name) DO UPDATE SET
                        favorite = excluded.favorite,
                        calendar_filename = excluded.calendar_filename
                """, (
                    club["name"],
                    club["favorite"],
                    club["filename"]
                ))

        print("Club synchronization complete.")

        rows = conn.execute("""
            SELECT * FROM clubs
            ORDER BY club_id
        """).fetchall()

        for row in rows:
            print(f'{row["club_id"]}: {row["name"]}')

    finally:
        conn.close()

if __name__ == "__main__":
    initialize_database()
    sync_clubs()
