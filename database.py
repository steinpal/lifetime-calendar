import sqlite3
import json
from pathlib import Path
from datetime import datetime, timezone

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
                            'NO_WAITLIST',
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
                            'NO_WAITLIST',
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

def utc_now():
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc).isoformat(
        timespec="microseconds"
    )

def insert_class(club_name, fitness_class):
    """Insert a new class and its initial history."""

    conn = get_connection()
    timestamp = utc_now()

    try:
        with conn:
            # Look up the club's internal ID
            club = conn.execute("""
                SELECT club_id
                FROM clubs
                WHERE name = ?
            """, (club_name,)).fetchone()

            if club is None:
                raise ValueError(f"Unknown club: {club_name}")

            # Create the class record
            cursor = conn.execute("""
                INSERT INTO classes (
                    club_id,
                    class_date,
                    start_time,
                    duration_minutes,
                    name,
                    category,
                    instructor,
                    reservation_status,
                    first_seen,
                    last_seen,
                    last_modified
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                club["club_id"],
                fitness_class["date"],
                fitness_class["time"],
                fitness_class["duration_minutes"],
                fitness_class["name"],
                fitness_class["category"],
                fitness_class["instructor"],
                fitness_class["reservation_status"],
                timestamp,
                timestamp,
                timestamp
            ))

            class_id = cursor.lastrowid

            # Record the initial availability observation
            conn.execute("""
                INSERT INTO availability (
                    class_id,
                    observed_at,
                    reservation_status
                )
                VALUES (?, ?, ?)
            """, (
                class_id,
                timestamp,
                fitness_class["reservation_status"]
            ))

            # Create the initial changelog entry
            conn.execute("""
                INSERT INTO class_changes (
                    class_id,
                    changed_at,
                    revision,
                    field_name,
                    old_value,
                    new_value
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                class_id,
                timestamp,
                0,
                "record",
                None,
                "CREATED"
            ))

        return class_id

    finally:
        conn.close()

def sync_class(club_name, fitness_class):
    """Insert a new class or synchronize an existing one."""

    conn = get_connection()
    timestamp = utc_now()

    try:
        with conn:
            # Find the existing class using its unique identity
            existing = conn.execute("""
                SELECT classes.*
                FROM classes
                JOIN clubs
                    ON classes.club_id = clubs.club_id
                WHERE clubs.name = ?
                    AND class_date = ?
                    AND start_time = ?
                    AND classes.name = ?
            """, (
                club_name,
                fitness_class["date"],
                fitness_class["time"],
                fitness_class["name"]
            )).fetchone()

            # If the class is new, use our insertion function
            if existing is None:
                return insert_class(club_name, fitness_class)

            class_id = existing["class_id"]
            revision = existing["revision"]

            # Define fields that can change
            tracked_fields = [
                "duration_minutes",
                "category",
                "instructor",
                "reservation_status"
            ]
            # Preserve the actual observed reservation status
            observed_status = fitness_class["reservation_status"]

            # Copy incoming data to avoid modifying the caller's dictionary
            fitness_class = fitness_class.copy()

            # Preserve the last known status if availability is unknown
            if observed_status == "UNKNOWN":
                fitness_class["reservation_status"] = existing["reservation_status"]

            changes = {}

            # Compare incoming values against stored values
            for field in tracked_fields:
                old_value = existing[field]
                new_value = fitness_class[field]

                if old_value != new_value:
                    changes[field] = (old_value, new_value)
            # Detect a missing or cancelled class reappearing
            if existing["schedule_status"] != "ACTIVE":
                changes["schedule_status"] = (
                    existing["schedule_status"],
                    "ACTIVE"
                )
            # Increment revision only if something changed
            if changes:
                revision += 1

                for field, values in changes.items():
                    old_value, new_value = values

                    conn.execute("""
                        INSERT INTO class_changes (
                            class_id,
                            changed_at,
                            revision,
                            field_name,
                            old_value,
                            new_value
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        class_id,
                        timestamp,
                        revision,
                        field,
                        old_value,
                        new_value
                    ))

                conn.execute("""
                    UPDATE classes
                    SET duration_minutes = ?,
                        category = ?,
                        instructor = ?,
                        reservation_status = ?,
                        last_modified = ?,
                        revision = ?
                    WHERE class_id = ?
                """, (
                    fitness_class["duration_minutes"],
                    fitness_class["category"],
                    fitness_class["instructor"],
                    fitness_class["reservation_status"],
                    timestamp,
                    revision,
                    class_id
                ))

            # Update observation timestamp and restore active status
            conn.execute("""
                UPDATE classes
                SET last_seen = ?,
                    schedule_status = 'ACTIVE',
                    missing_count = 0
                WHERE class_id = ?
            """, (
                timestamp,
                class_id
            ))

            # Record every availability observation
            conn.execute("""
                INSERT INTO availability (
                    class_id,
                    observed_at,
                    reservation_status
                )
                VALUES (?, ?, ?)
            """, (
                class_id,
                timestamp,
                observed_status
            ))

        return class_id

    finally:
        conn.close()

def find_missing_classes(
    club_name,
    target_date,
    observed_class_ids,
    cutoff_time
):
    """Identify future classes absent from an extraction."""

    conn = get_connection()

    try:
        records = conn.execute("""
            SELECT classes.*
            FROM classes
            JOIN clubs
                ON classes.club_id = clubs.club_id
            WHERE clubs.name = ?
                AND class_date = ?
                AND start_time > ?
                AND schedule_status IN ('ACTIVE', 'MISSING')
        """, (
            club_name,
            target_date,
            cutoff_time
        )).fetchall()

        observed_ids = set(observed_class_ids)

        missing_classes = [
            record
            for record in records
            if record["class_id"] not in observed_ids
        ]

        return missing_classes

    finally:
        conn.close()

def reconcile_missing_classes(
    club_name,
    target_date,
    observed_class_ids,
    cutoff_time
):
    """Update missing classes after a successful extraction."""

    missing_classes = find_missing_classes(
        club_name,
        target_date,
        observed_class_ids,
        cutoff_time
    )

    conn = get_connection()
    timestamp = utc_now()

    missing_count = 0
    cancelled_count = 0

    try:
        with conn:
            for record in missing_classes:

                class_id = record["class_id"]
                old_status = record["schedule_status"]
                new_count = record["missing_count"] + 1

                # Require two observations before cancellation
                if new_count >= 2:
                    new_status = "CANCELLED"
                    cancelled_count += 1
                else:
                    new_status = "MISSING"
                    missing_count += 1

                revision = record["revision"] + 1

                # Update the class record
                conn.execute("""
                    UPDATE classes
                    SET schedule_status = ?,
                        missing_count = ?,
                        revision = ?,
                        last_modified = ?
                    WHERE class_id = ?
                """, (
                    new_status,
                    new_count,
                    revision,
                    timestamp,
                    class_id
                ))

                # Record the status transition
                conn.execute("""
                    INSERT INTO class_changes (
                        class_id,
                        changed_at,
                        revision,
                        field_name,
                        old_value,
                        new_value
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    class_id,
                    timestamp,
                    revision,
                    "schedule_status",
                    old_status,
                    new_status
                ))

        return {
            "missing": missing_count,
            "cancelled": cancelled_count
        }

    finally:
        conn.close()

def start_extraction_run(club_name, target_date, settings):
    """Create a record for a new extraction run."""

    conn = get_connection()

    try:
        with conn:
            club = conn.execute("""
                SELECT club_id
                FROM clubs
                WHERE name = ?
            """, (club_name,)).fetchone()

            if club is None:
                raise ValueError(f"Unknown club: {club_name}")

            cursor = conn.execute("""
                INSERT INTO extraction_runs (
                    club_id,
                    target_date,
                    started_at,
                    status,
                    settings_snapshot
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                club["club_id"],
                target_date,
                utc_now(),
                "RUNNING",
                json.dumps(settings)
            ))

            return cursor.lastrowid

    finally:
        conn.close()

def finish_extraction_run(
    run_id,
    status,
    runtime_seconds,
    metrics,
    error_message=None
):
    """Finalize an extraction run with performance metrics."""

    conn = get_connection()

    try:
        with conn:
            conn.execute("""
                UPDATE extraction_runs
                SET finished_at = ?,
                    status = ?,
                    runtime_seconds = ?,
                    screen_captures = ?,
                    scroll_count = ?,
                    capture_retries = ?,
                    recovery_count = ?,
                    total_classes = ?,
                    matching_classes = ?,
                    error_message = ?
                WHERE run_id = ?
            """, (
                utc_now(),
                status,
                round(runtime_seconds, 3),
                metrics["screen_captures"],
                metrics["scroll_count"],
                metrics["capture_retries"],
                metrics["recovery_count"],
                metrics["total_classes"],
                metrics["matching_classes"],
                error_message,
                run_id
            ))

    finally:
        conn.close()

if __name__ == "__main__":
    initialize_database()
    sync_clubs()
