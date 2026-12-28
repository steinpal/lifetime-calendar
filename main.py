
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
import re
import time
import json
from datetime import datetime, date, timedelta
import database

# CONFIGURATION
adb = Path.home() / "AppData/Local/Android/Sdk/platform-tools/adb.exe"

# Load configuration from JSON file
config_path = Path(__file__).parent / "config.json"

with open(config_path, encoding="utf-8") as file:
    config = json.load(file)

MAX_SCROLLS = config["max_scrolls"]
SCROLL_DELAY = config["scroll_delay"]
CLASS_FILTERS = config["class_filters"]

# Performance instrumentation
metrics = {
    "screen_captures": 0,
    "scroll_count": 0,
    "capture_retries": 0,
    "recovery_count": 0,
    "total_classes": 0,
    "matching_classes": 0
}


def reset_metrics():
    """Reset performance counters for a new extraction."""
    for key in metrics:
        metrics[key] = 0

# Execute an ADB command
def run_adb(*args):
    result = subprocess.run(
        [str(adb), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True
    )
    return result.stdout


# Capture the current screen with automatic retries
def capture_screen():

    max_attempts = 5

    for attempt in range(max_attempts):

        try:

            run_adb(
                "shell", "uiautomator", "dump",
                "/sdcard/window.xml"
            )

            xml_data = run_adb(
                "shell", "cat", "/sdcard/window.xml"
            )

            root = ET.fromstring(xml_data)
            metrics["screen_captures"] += 1
            return root

        except (subprocess.CalledProcessError, ET.ParseError) as error:
            if attempt < max_attempts - 1:
                metrics["capture_retries"] += 1
            print(
                f"WARNING: Screen capture failed "
                f"({attempt + 1}/{max_attempts})"
            )

            if isinstance(error, subprocess.CalledProcessError):
                print(f"ADB error: {error.stderr}")

            if attempt == max_attempts - 1:
                raise RuntimeError(
                    "Screen capture failed after 5 attempts."
                ) from error

            time.sleep(3)

# Identify the currently selected date
def get_selected_date(root):
    for node in root.iter("node"):
        resource_id = node.get("resource-id", "")

        if (
            resource_id.endswith(":id/dayDate")
            and node.get("selected") == "true"
        ):
            return node.get("content-desc")

    raise RuntimeError("Could not identify selected date.")

# Convert an Android date description into a Python date
def parse_schedule_date(description):

    # Remove the weekday
    date_text = description.split(", ", 1)[1]

    # Remove ordinal suffixes (ST, ND, RD, TH)
    date_text = re.sub(
        r"(\d+)(ST|ND|RD|TH)\b",
        r"\1",
        date_text
    )

    today = date.today()

    # Consider adjacent years to handle December/January
    candidates = []

    for year in range(today.year - 1, today.year + 2):

        try:
            candidate = datetime.strptime(
                f"{date_text} {year}",
                "%B %d %Y"
            ).date()

            candidates.append(candidate)

        except ValueError:
            continue

    # Choose the date closest to today
    return min(
        candidates,
        key=lambda d: abs(d - today)
    )

# Tap the center of an Android interface element
def tap_node(node):
    bounds = node.get("bounds", "")
    coordinates = re.findall(r"\d+", bounds)

    x1, y1, x2, y2 = map(int, coordinates)

    x = (x1 + x2) // 2
    y = (y1 + y2) // 2

    print(f"Tapping coordinates: {x}, {y}")

    run_adb("shell", "input", "tap", str(x), str(y))
    time.sleep(2)

# Find an interface element by its text or description
def find_element(root, label):
    for node in root.iter("node"):
        if (
            node.get("text") == label
            or node.get("content-desc") == label
        ):
            return node

    raise RuntimeError(f"Could not find element: {label}")

# Navigate to the next calendar date
def select_next_date():
    root = capture_screen()
    current_date = parse_schedule_date(
        get_selected_date(root)
    )

    expected_date = current_date + timedelta(days=1)
    dates = [
        node for node in root.iter("node")
        if node.get("resource-id", "").endswith(":id/dayDate")
    ]

    for i, node in enumerate(dates):
        if node.get("selected") == "true":

            # If Saturday, advance to the next week
            if i + 1 >= len(dates):

                print("End of week. Advancing calendar...")

                run_adb(
                    "shell", "input", "swipe",
                    "950", "272", "130", "272", "600"
                )

                time.sleep(3)

                actual = get_selected_date(capture_screen())

                if parse_schedule_date(actual) != expected_date:
                    raise RuntimeError("Week navigation failed.")

                print(f"Confirmed selected date: {actual}")
                return

            # Otherwise, select the next visible date
            next_date = dates[i + 1]
            target = next_date.get("content-desc")

            print(f"Navigating to: {target}")

            tap_node(next_date)

            actual = get_selected_date(capture_screen())

            if parse_schedule_date(actual) != expected_date:
                raise RuntimeError("Date navigation failed.")

            print(f"Confirmed selected date: {actual}")
            return

    raise RuntimeError("Could not locate current date.")



# Extract visible classes
def extract_classes(root):
    classes = []

    for node in root.iter("node"):
        texts = [
            child.get("text")
            for child in node
            if child.get("text")
        ]

        if len(texts) >= 4 and re.fullmatch(
            r"\d{1,2}:\d{2} [AP]M", texts[0]
        ):
            # Check for a waitlist badge within the class card
            has_waitlist = any(
                child.get("content-desc", "").upper() == "WAITLIST"
                for child in node.iter("node")
            )

            reservation_status = (
                "WAITLIST" if has_waitlist else "NO_WAITLIST"
            )

            fitness_class = (
                texts[0],
                texts[1],
                texts[2],
                texts[3],
                reservation_status
            )

            classes.append(fitness_class)

    return classes

# Scroll down the schedule
def scroll_down():
    run_adb(
        "shell", "input", "swipe",
        "540", "1850", "540", "825", "600"
    )

    metrics["scroll_count"] += 1

    time.sleep(SCROLL_DELAY)

# Identify the category of a fitness class
def classify_class(name):
    name = name.upper()

    for category, keywords in CLASS_FILTERS.items():
        for keyword in keywords:
            pattern = r"\b" + re.escape(keyword.upper()) + r"\b"

            if re.search(pattern, name):
                return category

    return None

# Switch clubs using a saved filter favorite
def select_club(favorite):

    print(f"\nSelecting club favorite: {favorite}")

    # Open the filters menu
    root = capture_screen()
    filters = find_element(root, "Filters")
    tap_node(filters)

    # Open the Favorites tab
    root = capture_screen()
    favorites = find_element(root, "Favorites")
    tap_node(favorites)

    # Select the requested saved favorite
    root = capture_screen()
    target = find_element(root, favorite)
    tap_node(target)

    # Allow the schedule to refresh
    time.sleep(5)

    print(f"Requested favorite: {favorite}")

# Verify that the displayed classes belong to the correct club
def verify_club(expected_club):

    for attempt in range(5):

        root = capture_screen()
        classes = extract_classes(root)

        if classes and all(
            instructor.endswith(" • " + expected_club)
            for _, _, _, instructor, _ in classes
        ):
            print(f"Confirmed club: {expected_club}")
            return

        print(f"Waiting for club refresh ({attempt + 1}/5)")
        time.sleep(3)

    raise RuntimeError(
        f"Could not verify club: {expected_club}"
    )

# Return to today's schedule
def select_today():

    print("\nReturning to today's schedule...")

    root = capture_screen()

    # Check whether today is already selected
    current_date = parse_schedule_date(
        get_selected_date(root)
    )

    if current_date == date.today():
        print(f"Already on today's date: {current_date}")
        return

    # Find and tap the today button
    today_button = find_element(
        root, "Jump to today's schedule"
    )

    tap_node(today_button)

    # Verify successful navigation
    actual = get_selected_date(capture_screen())
    actual_date = parse_schedule_date(actual)

    if actual_date != date.today():
        raise RuntimeError(
            f"Expected today's date, but found {actual_date}"
        )

    print(f"Confirmed today's date: {actual_date}")

# Recover from an accidentally opened class
def capture_schedule(expected_date):

    root = capture_screen()

    try:
        actual_date = get_selected_date(root)

    except RuntimeError:

        # Check whether we opened a class detail page
        is_class_detail = any(
            "Reserve a Spot" in node.get("text", "")
            or "Reserve a Spot" in node.get("content-desc", "")
            or node.get("text") == "What to Expect"
            for node in root.iter("node")
        )

        if not is_class_detail:
            raise RuntimeError(
                "Unexpected screen. Cannot safely recover."
            )

        print("WARNING: Accidentally opened class details.")
        print("Attempting recovery...")
        metrics["recovery_count"] += 1
        run_adb("shell", "input", "keyevent", "4")

        time.sleep(3)

        root = capture_screen()
        actual_date = get_selected_date(root)

        print("Returned to schedule.")

    if actual_date != expected_date:
        raise RuntimeError("Unexpected date change.")

    return root

# Extract an entire day's schedule
def extract_day():
    all_classes = {}
    previous_screen = None
    unchanged_count = 0

    expected_date = get_selected_date(capture_screen())

    print(f"\nExtracting: {expected_date}")

    for i in range(MAX_SCROLLS + 1):

        root = capture_schedule(expected_date)

        visible_classes = extract_classes(root)

        if not visible_classes:
            raise RuntimeError("No visible classes found.")

        previous_total = len(all_classes)
        # Store the latest reservation status for each class
        for fitness_class in visible_classes:
            class_identity = fitness_class[:4]
            reservation_status = fitness_class[4]
            all_classes[class_identity] = reservation_status
            new_classes = len(all_classes) - previous_total

        print(
            f"Capture {i + 1:>2}: "
            f"{new_classes:>2} new | "
            f"{len(all_classes):>2} total | "
            f"{visible_classes[0][0]:>8} to "
            f"{visible_classes[-1][0]:>8}"
        )


        if visible_classes == previous_screen:
            unchanged_count += 1
        else:
            unchanged_count = 0

        if unchanged_count >= 2:
            print("Likely end of schedule reached.")
            break

        previous_screen = visible_classes

        if i < MAX_SCROLLS:
            scroll_down()

    else:
        raise RuntimeError("Scroll limit reached.")

    # Filter and sort the collected classes
    from datetime import datetime

    filtered_classes = []

    for (
        start_time, duration, name, instructor
        ), reservation_status in all_classes.items():

        category = classify_class(name)

        if category is not None:
            filtered_classes.append({
                "date": parse_schedule_date(expected_date),
                "time": start_time,
                "duration": duration,
                "name": name,
                "instructor": instructor,
                "category": category,
                "reservation_status": reservation_status
            })

    filtered_classes.sort(
        key=lambda c: datetime.strptime(
            c["time"], "%I:%M %p"
        )
    )
    metrics["total_classes"] = len(all_classes)
    metrics["matching_classes"] = len(filtered_classes)
    print(f"Total classes: {len(all_classes)}")
    print(f"Matching classes: {len(filtered_classes)}")

    return filtered_classes

# Ensure Life Time is displaying the class schedule
def ensure_schedule_screen():

    print("\nChecking current application screen...")

    for attempt in range(10):

        root = capture_screen()

        # State 1: Class schedule already open
        try:
            get_selected_date(root)
            find_element(root, "Filters")
        except RuntimeError:
            pass
        else:
            print("Schedule screen confirmed.")
            return

        # State 2: Intermediate schedules menu
        is_schedule_menu = any(
            node.get("text") == "Schedules"
            for node in root.iter("node")
        )
        if is_schedule_menu:
            print("Schedules menu detected.")

            try:
                favorite = find_element(root, "Calendar Edina")
            except RuntimeError:
                print("Waiting for favorites to load...")
                time.sleep(5)
                continue

            print("Opening Calendar Edina...")
            tap_node(favorite)
            time.sleep(5)
            continue

        # State 3: Bottom navigation available
        navigation = next(
            (
                node for node in root.iter("node")
                if node.get("resource-id", "").endswith(
                    ":id/bottom_nav_compose"
                )
            ),
            None
        )

        if navigation is not None:
            print("Navigating to schedules menu...")

            schedule_button = find_element(
                navigation, "Schedule"
            )

            tap_node(schedule_button)
            time.sleep(3)
            continue

        # Allow time for application loading
        time.sleep(3)

    raise RuntimeError("Unable to open schedule screen.")

# MAIN PROGRAM
ensure_schedule_screen()

database.initialize_database()
database.sync_clubs()
DAYS_TO_COLLECT = 8

all_schedules = {}

for club in config["clubs"]:

    club_name = club["name"]

    print("\n" + "=" * 50)
    print(f"PROCESSING CLUB: {club_name}")
    print("=" * 50)

    # Select and verify the club and starting date
    select_club(club["favorite"])
    select_today()
    verify_club(club_name)

    schedule = []

    # Collect each day's classes
    for day in range(DAYS_TO_COLLECT):

        print(f"\nDAY {day + 1} OF {DAYS_TO_COLLECT}")

        reset_metrics()

        target_date = parse_schedule_date(
            get_selected_date(capture_screen())
        ).isoformat()

        reset_metrics()

        settings = {
            "max_scrolls": MAX_SCROLLS,
            "scroll_delay": SCROLL_DELAY,
            "swipe_duration_ms": 600,
            "swipe_distance_px": 1025,
            "display_density": 140,
            "font_scale": 1.0,
            "display_resolution": "1080x2400",
            "class_filters": CLASS_FILTERS
        }

        run_id = database.start_extraction_run(
            club_name,
            target_date,
            settings
        )

        start_time = time.perf_counter()

        try:
            daily_classes = extract_day()

        except Exception as error:
            database.finish_extraction_run(
                run_id,
                "FAILED",
                time.perf_counter() - start_time,
                metrics,
                str(error)
            )
            raise

        extraction_runtime = time.perf_counter() - start_time

        schedule.extend(daily_classes)
        database.finish_extraction_run(
            run_id,
            "SUCCESS",
            extraction_runtime,
            metrics
        )

        print("\nPERFORMANCE SUMMARY")
        print("-" * 50)
        print(f'Run ID:          {run_id}')
        print(f'Runtime:         {extraction_runtime:.2f} seconds')
        print(f'Screen captures: {metrics["screen_captures"]}')
        print(f'Scrolls:         {metrics["scroll_count"]}')
        print(f'Capture retries: {metrics["capture_retries"]}')
        print(f'Recoveries:      {metrics["recovery_count"]}')
        print(f'Total classes:   {metrics["total_classes"]}')
        print(f'Matching classes:{metrics["matching_classes"]:>3}')
        print("-" * 50)

        for fitness_class in daily_classes:

            db_class = {
                "date": fitness_class["date"].isoformat(),
                "time": datetime.strptime(
                    fitness_class["time"], "%I:%M %p"
                ).strftime("%H:%M"),
                "duration_minutes": int(
                    re.search(
                        r"(\d+)\s*min",
                        fitness_class["duration"]
                    ).group(1)
                ),
                "name": fitness_class["name"],
                "category": fitness_class["category"],
                "instructor": fitness_class["instructor"].split(" • ")[0],
                "reservation_status": fitness_class["reservation_status"]
            }

            class_id = database.sync_class(
                club_name,
                db_class
            )


        print(f"Synchronized {len(daily_classes)} classes.")

        if day < DAYS_TO_COLLECT - 1:
            select_next_date()

    # Store the completed club schedule
    all_schedules[club_name] = schedule

# Display results
print("\n" + "=" * 50)
print("EXTRACTION SUMMARY")
print("=" * 50)

for club_name, schedule in all_schedules.items():

    print(f"\n{club_name}")
    print(f"Total matching classes: {len(schedule)}")

    current_date = None

    for fitness_class in schedule:

        if fitness_class["date"] != current_date:
            current_date = fitness_class["date"]
            print(f"\n{current_date}")

        waitlist_flag = (
            "[WAITLIST]"
            if fitness_class["reservation_status"] == "WAITLIST"
            else ""
        )

        print(
            f'{fitness_class["time"]:>8} | '
            f'{fitness_class["duration"]:>6} | '
            f'{fitness_class["name"]:<45} '
            f'{waitlist_flag}'
        )
