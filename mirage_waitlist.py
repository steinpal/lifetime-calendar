
import database

conn = database.get_connection()

try:
    # Disable foreign key enforcement during table reconstruction.
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("BEGIN IMMEDIATE")

    for table in ("classes", "availability"):

        # Retrieve the existing table definition.
        schema = conn.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'table' AND name = ?",
            (table,)
        ).fetchone()["sql"]

        # Skip tables that have already been migrated.
        if "'NO_WAITLIST'" in schema:
            print(f"{table}: already migrated")
            continue

        original_count = conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

        # Preserve existing indexes and triggers.
        objects = conn.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE tbl_name = ? "
            "AND type IN ('index', 'trigger') "
            "AND sql IS NOT NULL",
            (table,)
        ).fetchall()

        # Create the revised table.
        new_schema = schema.replace(
            f"CREATE TABLE {table}",
            f"CREATE TABLE {table}_new",
            1
        ).replace(
            "'WAITLIST',",
            "'WAITLIST', 'NO_WAITLIST',",
            1
        )

        conn.execute(new_schema)

        # Copy every existing record.
        conn.execute(
            f"INSERT INTO {table}_new "
            f"SELECT * FROM {table}"
        )

        new_count = conn.execute(
            f"SELECT COUNT(*) FROM {table}_new"
        ).fetchone()[0]

        if original_count != new_count:
            raise RuntimeError(f"Record count mismatch: {table}")

        # Replace the original table.
        conn.execute(f"DROP TABLE {table}")
        conn.execute(
            f"ALTER TABLE {table}_new RENAME TO {table}"
        )

        # Restore indexes and triggers.
        for obj in objects:
            conn.execute(obj["sql"])

        print(f"{table}: {new_count} records preserved")

    # Validate the migrated database before committing.
    violations = conn.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    if violations:
        raise RuntimeError("Foreign key validation failed.")

    integrity = conn.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]

    if integrity != "ok":
        raise RuntimeError(integrity)

    conn.commit()

    print("\nMigration successful.")
    print("Foreign key check: PASSED")
    print("Database integrity: PASSED")

except Exception:
    conn.rollback()
    print("Migration failed. Changes rolled back.")
    raise

finally:
    conn.execute("PRAGMA foreign_keys = ON")
    conn.close()
