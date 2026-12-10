
from icalendar import Calendar
from calendar_generator import OUTPUT_DIR, get_classes


clubs = {
    "Edina at Southdale": "edina.ics",
    "St. Louis Park": "slp.ics"
}

all_uids = set()

for club_name, filename in clubs.items():

    path = OUTPUT_DIR / filename

    calendar = Calendar.from_ical(path.read_bytes())
    events = calendar.walk("VEVENT")

    expected = {
        f'class-{c["class_id"]}@lifetime-calendar': c
        for c in get_classes(club_name)
    }

    assert len(events) == len(expected), "Event count mismatch"

    for event in events:

        uid = str(event["uid"])

        assert uid not in all_uids, f"Duplicate UID: {uid}"
        all_uids.add(uid)

        assert uid in expected, f"Unexpected event: {uid}"

        fitness_class = expected[uid]

        assert str(event["location"]) == club_name
        assert str(event["transp"]) == "TRANSPARENT"
        assert str(event["status"]) == "CONFIRMED"

        assert event.decoded("dtend") > event.decoded("dtstart")

        assert int(event["sequence"]) == fitness_class["revision"]

        assert not event.walk("VALARM"), "Unexpected reminder"

        waitlisted = fitness_class["reservation_status"] == "WAITLIST"

        assert str(event["summary"]).startswith("[WAITLIST]") == waitlisted

        assert "CHANGE HISTORY" in str(event["description"])

    print(f"\n{club_name}")
    print("-" * 50)
    print(f"Events validated: {len(events)}")
    print("Calendar parsing: PASS")
    print("Database parity:  PASS")
    print("Event identity:   PASS")
    print("Waitlist flags:   PASS")
    print("Transparency:     PASS")
    print("No reminders:     PASS")
    print("Revision numbers: PASS")
    print("Descriptions:     PASS")

print(f"\nTotal validated events: {len(all_uids)}")
print("CALENDAR VALIDATION PASSED")
