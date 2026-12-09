
import database
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

test_class = {
    "date": "2026-12-15",
    "time": "17:00",
    "duration_minutes": 60,
    "name": "TEST - GTX: FULL BODY",
    "category": "GTX",
    "instructor": "Alex",
    "reservation_status": "AVAILABLE"
}

with TemporaryDirectory() as temp_dir:

    # Initialize isolated test database
    database.DATA_DIR = Path(temp_dir)
    database.DB_PATH = database.DATA_DIR / "test.db"

    database.initialize_database()
    database.sync_clubs()

    club_name = "Edina at Southdale"

    # Simulate the lifecycle of a class
    scenarios = [
        ("Initial discovery", {}, 0),
        ("No changes", {}, 0),
        ("Instructor substitution", {
            "instructor": "Sarah"
        }, 1),
        ("Class fills up", {
            "reservation_status": "WAITLIST"
        }, 2),
        ("Spot reopens", {
            "reservation_status": "AVAILABLE"
        }, 3),
        ("Multiple simultaneous changes", {
            "instructor": "Michael",
            "reservation_status": "WAITLIST",
            "duration_minutes": 45
        }, 4),
        ("Unknown availability", {
            "reservation_status": "UNKNOWN"
        }, 4),
        ("Waitlist reconfirmed", {
            "reservation_status": "WAITLIST"
        }, 4)
    ]

    original_id = None
    original_first_seen = None

    for description, updates, expected_revision in scenarios:

        print(f"\nTEST: {description}")

        test_class.update(updates)

        class_id = database.sync_class(
            club_name,
            test_class
        )

        conn = database.get_connection()

        try:
            record = conn.execute("""
                SELECT *
                FROM classes
                WHERE class_id = ?
            """, (class_id,)).fetchone()

            if original_id is None:
                original_id = class_id
                original_first_seen = record["first_seen"]

            # Verify persistent identity
            assert class_id == original_id
            assert record["first_seen"] == original_first_seen

            # Verify current values
            assert record["revision"] == expected_revision
            assert record["instructor"] == test_class["instructor"]
            if test_class["reservation_status"] == "UNKNOWN":
                assert record["reservation_status"] == "WAITLIST"
            else:
                assert (
                    record["reservation_status"]
                    == test_class["reservation_status"]
                )

            print(f'Class ID: {class_id}')
            print(f'Revision: {record["revision"]}')
            print(f'Instructor: {record["instructor"]}')
            print(f'Status: {record["reservation_status"]}')
            print("PASS")

        finally:
            conn.close()

    # Test transaction rollback
    print("\nTEST: Transaction rollback")

    invalid_class = test_class.copy()

    invalid_class["instructor"] = "Invalid Instructor"
    invalid_class["duration_minutes"] = 0

    try:
        database.sync_class(club_name, invalid_class)

    except sqlite3.IntegrityError:
        print("Expected database constraint violation.")

    else:
        raise AssertionError(
            "Invalid class was accepted."
        )

    conn = database.get_connection()

    try:
        record = conn.execute("""
            SELECT *
            FROM classes
            WHERE class_id = ?
        """, (original_id,)).fetchone()

        assert record["instructor"] == "Michael"
        assert record["duration_minutes"] == 45
        assert record["revision"] == 4

        print("Original class data preserved.")
        print("PASS")

    finally:
        conn.close()

    # Verify final database contents
    conn = database.get_connection()

    try:
        expected_counts = {
            "classes": 1,
            "availability": 8,
            "class_changes": 7
        }

        print("\nFINAL RECORD COUNTS")

        for table, expected in expected_counts.items():
            count = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            print(f"{table}: {count} records")
            assert count == expected
        unknown_count = conn.execute("""
            SELECT COUNT(*)
            FROM availability
            WHERE reservation_status = 'UNKNOWN'
        """).fetchone()[0]

        assert unknown_count == 1
        print("Unknown observation preserved: PASS")

        # Display the class changelog
        print("\nCLASS CHANGELOG")

        changes = conn.execute("""
            SELECT *
            FROM class_changes
            ORDER BY revision
        """).fetchall()

        for change in changes:
            print(
                f'Rev {change["revision"]} | '
                f'{change["field_name"]} | '
                f'{change["old_value"]} -> '
                f'{change["new_value"]}'
            )

        print("\nAll synchronization tests passed.")

    finally:
        conn.close()

        # Test missing-class identification
        print("\nTEST: Missing-class identification")

        # Class is present in the latest extraction
        missing = database.find_missing_classes(
            club_name,
            "2026-12-15",
            [original_id],
            ""
        )

        assert len(missing) == 0
        print("Observed class excluded: PASS")

        # Class is absent from the latest extraction
        missing = database.find_missing_classes(
            club_name,
            "2026-12-15",
            [],
            ""
        )

        assert len(missing) == 1
        assert missing[0]["class_id"] == original_id
        print("Missing class identified: PASS")

        # Class has already started
        missing = database.find_missing_classes(
            club_name,
            "2026-12-15",
            [],
            "18:00"
        )

        assert len(missing) == 0
        print("Past class excluded: PASS")

        # Extraction is for a different club
        missing = database.find_missing_classes(
            "St. Louis Park",
            "2026-12-15",
            [],
            ""
        )

        assert len(missing) == 0
        print("Different club excluded: PASS")

        # Extraction is for a different date
        missing = database.find_missing_classes(
            club_name,
            "2026-12-16",
            [],
            ""
        )

        assert len(missing) == 0
        print("Different date excluded: PASS")

        print("\nAll missing-class tests passed.")

        # Test cancellation reconciliation
        print("\nTEST: Cancellation lifecycle")

        scenarios = [
            ("First absence", "MISSING", 1, 5, 1, 0),
            ("Second absence", "CANCELLED", 2, 6, 0, 1),
            ("Third absence", "CANCELLED", 2, 6, 0, 0)
        ]

        for (
            description,
            expected_status,
            expected_missing_count,
            expected_revision,
            expected_missing,
            expected_cancelled
        ) in scenarios:

            print(f"\n{description}")

            result = database.reconcile_missing_classes(
                club_name,
                "2026-12-15",
                [],
                ""
            )

            assert result["missing"] == expected_missing
            assert result["cancelled"] == expected_cancelled

            conn = database.get_connection()

            try:
                record = conn.execute("""
                    SELECT *
                    FROM classes
                    WHERE class_id = ?
                """, (original_id,)).fetchone()

                assert record["schedule_status"] == expected_status
                assert record["missing_count"] == expected_missing_count
                assert record["revision"] == expected_revision
                assert record["first_seen"] == original_first_seen

                print(f'Status: {record["schedule_status"]}')
                print(f'Missing count: {record["missing_count"]}')
                print(f'Revision: {record["revision"]}')
                print("PASS")

            finally:
                conn.close()

        print("\nAll cancellation tests passed.")

        # Test class reactivation
        print("\nTEST: Class reactivation")

        class_id = database.sync_class(
            club_name,
            test_class
        )

        conn = database.get_connection()

        try:
            record = conn.execute("""
                SELECT *
                FROM classes
                WHERE class_id = ?
            """, (class_id,)).fetchone()

            assert class_id == original_id
            assert record["first_seen"] == original_first_seen
            assert record["schedule_status"] == "ACTIVE"
            assert record["missing_count"] == 0
            assert record["revision"] == 7

            print("Original class ID preserved.")
            print("Born-on timestamp preserved.")
            print("Schedule status restored to ACTIVE.")
            print("Missing counter reset to zero.")
            print("Revision incremented to 7.")
            print("PASS")

        finally:
            conn.close()

        print("\nAll reactivation tests passed.")
