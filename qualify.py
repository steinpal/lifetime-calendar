
import database

conn = database.get_connection()

def report(title, query):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)

    for row in conn.execute(query):
        for key in row.keys():
            print(f"{key:<25} {row[key]}")
        print("-" * 60)


# 1. Extraction performance
report("EXTRACTION PERFORMANCE", """
    SELECT
        COUNT(*) AS total_runs,
        SUM(status = 'SUCCESS') AS successful_runs,
        SUM(status = 'FAILED') AS failed_runs,
        ROUND(SUM(runtime_seconds), 2) AS runtime_seconds,
        SUM(total_classes) AS total_classes,
        SUM(matching_classes) AS matching_classes,
        SUM(screen_captures) AS screen_captures,
        SUM(scroll_count) AS scrolls,
        SUM(capture_retries) AS retries,
        SUM(recovery_count) AS recoveries
    FROM extraction_runs
    WHERE run_id BETWEEN 33 AND 48
""")

# 2. Club and date coverage
report("CLUB COVERAGE", """
    SELECT
        clubs.name AS club,
        COUNT(*) AS runs,
        COUNT(DISTINCT target_date) AS unique_dates,
        MIN(target_date) AS first_date,
        MAX(target_date) AS last_date,
        SUM(matching_classes) AS matching_classes
    FROM extraction_runs
    JOIN clubs USING (club_id)
    WHERE run_id BETWEEN 33 AND 48
    GROUP BY clubs.name
""")

# 3. Current reservation status
report("RESERVATION STATUS", """
    SELECT
        reservation_status,
        COUNT(*) AS class_count
    FROM classes
    GROUP BY reservation_status
""")

# 4. Historical observations
report("DATABASE RECORD COUNTS", """
    SELECT
        (SELECT COUNT(*) FROM classes) AS classes,
        (SELECT COUNT(*) FROM availability) AS observations,
        (SELECT COUNT(*) FROM class_changes) AS changes
""")

# 5. Duplicate master records
report("DUPLICATE CLASS RECORDS", """
    SELECT COUNT(*) AS duplicate_groups
    FROM (
        SELECT club_id, class_date, start_time, name
        FROM classes
        GROUP BY club_id, class_date, start_time, name
        HAVING COUNT(*) > 1
    )
""")

# 6. Database integrity
report("DATABASE INTEGRITY", """
    PRAGMA integrity_check
""")

print("\nForeign key violations:",
      len(conn.execute("PRAGMA foreign_key_check").fetchall()))
report("BASELINE VS QUALIFICATION", """
    SELECT
        clubs.name AS club,
        target_date,
        MAX(CASE
            WHEN run_id BETWEEN 15 AND 30
            THEN matching_classes
        END) AS baseline,
        MAX(CASE
            WHEN run_id BETWEEN 33 AND 48
            THEN matching_classes
        END) AS qualification
    FROM extraction_runs
    JOIN clubs USING (club_id)
    WHERE run_id BETWEEN 15 AND 30
       OR run_id BETWEEN 33 AND 48
    GROUP BY clubs.name, target_date
    ORDER BY clubs.name, target_date
""")
report("MISSED CLASSES", """
    SELECT
        clubs.name AS club,
        class_date,
        start_time,
        classes.name AS class_name
    FROM classes
    JOIN clubs USING (club_id)
    WHERE reservation_status = 'UNKNOWN'
    ORDER BY club, class_date, start_time
""")
conn.close()
