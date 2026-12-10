
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo
from pathlib import Path
from icalendar import Calendar, Event

import database


# Calendar configuration
PROJECT_DIR = Path(__file__).parent
OUTPUT_DIR = PROJECT_DIR / "docs"
LOCAL_TIMEZONE = ZoneInfo("America/Chicago")
UTC = ZoneInfo("UTC")
DAYS_TO_EXPORT = 8


# Retrieve active classes from SQLite
def get_classes(club_name):

    today = datetime.now(LOCAL_TIMEZONE).date()
    last_date = today + timedelta(days=DAYS_TO_EXPORT - 1)

    conn = database.get_connection()

    try:
        rows = conn.execute("""
            SELECT
                classes.*,
                clubs.name AS club_name
            FROM classes
            JOIN clubs USING (club_id)
            WHERE clubs.name = ?
              AND class_date BETWEEN ? AND ?
              AND schedule_status = 'ACTIVE'
            ORDER BY class_date, start_time, classes.name
        """, (
            club_name,
            today.isoformat(),
            last_date.isoformat()
        )).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()


# Calculate calendar event start and end times
def get_event_times(fitness_class):

    class_date = date.fromisoformat(
        fitness_class["class_date"]
    )

    start_time = datetime.strptime(
        fitness_class["start_time"],
        "%H:%M"
    ).time()

    start = datetime.combine(
        class_date,
        start_time,
        tzinfo=LOCAL_TIMEZONE
    )

    start_utc = start.astimezone(UTC)

    end_utc = start_utc + timedelta(
        minutes=fitness_class["duration_minutes"]
    )

    return start_utc, end_utc


# Retrieve the revision history for a class
def get_class_history(class_id):

    conn = database.get_connection()

    try:
        rows = conn.execute("""
            SELECT
                changed_at,
                revision,
                field_name,
                old_value,
                new_value
            FROM class_changes
            WHERE class_id = ?
            ORDER BY revision DESC, change_id DESC
        """, (class_id,)).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()

# Convert stored UTC timestamps to readable local time
def format_timestamp(timestamp):

    return (
        datetime.fromisoformat(timestamp)
        .astimezone(LOCAL_TIMEZONE)
        .strftime("%m/%d/%Y %I:%M %p")
    )


# Convert database values into readable text
def format_value(value):

    if value is None:
        return "None"

    labels = {
        "NO_WAITLIST": "No waitlist",
        "WAITLIST": "Waitlist",
        "UNKNOWN": "Unknown",
        "NOT_OPEN": "Registration not open",
        "AVAILABLE": "Available"
    }

    return labels.get(value, str(value))

# Build the human-readable calendar description
def build_description(fitness_class):

    lines = [
        f'Instructor: {fitness_class["instructor"]}',
        f'Category: {fitness_class["category"]}',
        (
            "Reservation status: "
            + format_value(fitness_class["reservation_status"])
        ),
        "",
        "CALENDAROS RECORD",
        f'Class ID: {fitness_class["class_id"]}',
        (
            "First discovered: "
            + format_timestamp(fitness_class["first_seen"])
        ),
        (
            "Last verified: "
            + format_timestamp(fitness_class["last_seen"])
        ),
        f'Revision: {fitness_class["revision"]}',
        "",
        "CHANGE HISTORY"
    ]

    history = get_class_history(
        fitness_class["class_id"]
    )

    for change in history:

        lines.append(
            format_timestamp(change["changed_at"])
        )

        if change["revision"] == 0:

            lines.append("Class discovered")

        else:

            field = (
                change["field_name"]
                .replace("_", " ")
                .capitalize()
            )

            old = format_value(change["old_value"])
            new = format_value(change["new_value"])

            lines.append(f"{field}: {old} → {new}")

        lines.append("")

    return "\n".join(lines).rstrip()


# Convert a database class into an iCalendar event
def create_event(fitness_class):

    event = Event()

    start, end = get_event_times(fitness_class)

    # Persistent event identity
    event.add(
        "uid",
        f'class-{fitness_class["class_id"]}@lifetime-calendar'
    )

    # Event title and waitlist indicator
    title = fitness_class["name"]

    if fitness_class["reservation_status"] == "WAITLIST":
        title = f"[WAITLIST] {title}"

    event.add("summary", title)

    # Event timing
    event.add("dtstart", start)
    event.add("dtend", end)

    # Revision and timestamp metadata
    event.add("dtstamp", datetime.now(UTC))

    event.add(
        "created",
        datetime.fromisoformat(fitness_class["first_seen"])
    )

    event.add(
        "last-modified",
        datetime.fromisoformat(fitness_class["last_modified"])
    )

    event.add("sequence", fitness_class["revision"])

    # Calendar display properties
    event.add("location", fitness_class["club_name"])
    event.add("categories", [fitness_class["category"]])
    event.add("transp", "TRANSPARENT")
    event.add("status", "CONFIRMED")
    event.add(
        "description",
        build_description(fitness_class)
    )
    return event


# Assemble a complete calendar for one club
def create_calendar(club_name):

    calendar = Calendar()

    # Calendar metadata
    calendar.add("prodid", "-//CalendarOS//Life Time Calendar//EN")
    calendar.add("version", "2.0")
    calendar.add("calscale", "GREGORIAN")
    calendar.add("x-wr-calname", f"Life Time - {club_name}")
    calendar.add("x-wr-timezone", "America/Chicago")

    # Retrieve the club's scheduled classes
    classes = get_classes(club_name)

    if not classes:
        raise RuntimeError(
            f"No classes retrieved for {club_name}"
        )

    # Convert each class into a calendar event
    for fitness_class in classes:

        event = create_event(fitness_class)
        calendar.add_component(event)

    return calendar

# Write a calendar to disk
def write_calendar(calendar, filename):

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    output_path = OUTPUT_DIR / filename

    # Write to a temporary file first
    temp_path = output_path.with_suffix(".tmp")

    temp_path.write_bytes(
        calendar.to_ical()
    )

    # Replace the destination only after writing succeeds
    temp_path.replace(output_path)

    return output_path


# MAIN PROGRAM
if __name__ == "__main__":

    clubs = {
        "Edina at Southdale": "edina.ics",
        "St. Louis Park": "slp.ics"
    }

    print("\n" + "=" * 60)
    print("CALENDAROS - CALENDAR GENERATION")
    print("=" * 60)

    for club_name, filename in clubs.items():

        start_time = datetime.now(UTC)

        calendar = create_calendar(club_name)

        output_path = write_calendar(
            calendar,
            filename
        )

        event_count = len(
            calendar.walk("VEVENT")
        )

        runtime = (
            datetime.now(UTC) - start_time
        ).total_seconds()

        print(f"\n{club_name}")
        print("-" * 60)
        print(f"Events:     {event_count}")
        print(f"File:       {output_path.name}")
        print(f"Size:       {output_path.stat().st_size / 1024:.2f} KB")
        print(f"Runtime:    {runtime:.3f} seconds")
        print("Status:     SUCCESS")

    print("\nCalendar generation complete.")
