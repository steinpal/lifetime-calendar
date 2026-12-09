
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
import re
import time
import json

# CONFIGURATION
adb = Path.home() / "AppData/Local/Android/Sdk/platform-tools/adb.exe"

# Load configuration from JSON file
config_path = Path(__file__).parent / "config.json"

with open(config_path, encoding="utf-8") as file:
    config = json.load(file)

MAX_SCROLLS = config["max_scrolls"]
SCROLL_DELAY = config["scroll_delay"]
CLASS_FILTERS = config["class_filters"]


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


# Capture the current screen
def capture_screen():
    run_adb("shell", "uiautomator", "dump", "/sdcard/window.xml")
    xml_data = run_adb("shell", "cat", "/sdcard/window.xml")
    return ET.fromstring(xml_data)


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
            fitness_class = (
                texts[0],
                texts[1],
                texts[2],
                texts[3]
            )

            classes.append(fitness_class)

    return classes


# Scroll down the schedule
def scroll_down():
    run_adb(
        "shell", "input", "swipe",
        "540", "1850",
        "540", "1100",
        "600"
    )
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

# MAIN PROGRAM
all_classes = set()
previous_screen = None
unchanged_count = 0

print("Starting schedule extraction...\n")

for i in range(MAX_SCROLLS + 1):

    root = capture_screen()
    visible_classes = extract_classes(root)

    if not visible_classes:
        raise RuntimeError("No visible classes found.")

    previous_total = len(all_classes)
    all_classes.update(visible_classes)
    new_classes = len(all_classes) - previous_total

    print(
        f"Capture {i + 1}: "
        f"{len(visible_classes)} visible, "
        f"{new_classes} new, "
        f"{len(all_classes)} total"
    )

    # Detect an unchanged screen
    if visible_classes == previous_screen:
        unchanged_count += 1
    else:
        unchanged_count = 0

    if unchanged_count >= 2:
        print("\nLikely end of schedule reached.")
        break

    previous_screen = visible_classes

    if i < MAX_SCROLLS:
        scroll_down()

else:
    print("\nWARNING: Scroll limit reached. Schedule may be incomplete.")


# Sort classes chronologically
from datetime import datetime

sorted_classes = sorted(
    all_classes,
    key=lambda c: (
        datetime.strptime(c[0], "%I:%M %p"),
        c[2],
        c[3]
    )
)


# Display the complete results
# Filter classes using our configuration
filtered_classes = []

for fitness_class in sorted_classes:
    start_time, duration, name, instructor = fitness_class

    category = classify_class(name)

    if category is not None:
        filtered_classes.append(
            (start_time, duration, name, instructor, category)
        )


# Display the filtered results
print(f"\nTotal classes: {len(sorted_classes)}")
print(f"Matching classes: {len(filtered_classes)}")
print(f"Excluded classes: {len(sorted_classes) - len(filtered_classes)}")

print("\nYOUR FILTERED SCHEDULE\n")

for fitness_class in filtered_classes:
    start_time, duration, name, instructor, category = fitness_class

    print(f"{start_time} | {name}")
    print(f"  {duration} | {instructor}")
    print(f"  Category: {category}")
    print("-" * 40)


# Display category totals
print("\nCATEGORY SUMMARY\n")

for category in CLASS_FILTERS:
    count = sum(
        1 for fitness_class in filtered_classes
        if fitness_class[4] == category
    )

    print(f"{category}: {count}")