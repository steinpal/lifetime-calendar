
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
import re

# Locate the ADB executable
adb = Path.home() / "AppData/Local/Android/Sdk/platform-tools/adb.exe"


# Function to execute ADB commands
def run_adb(*args):
    result = subprocess.run(
        [str(adb), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True
    )
    return result.stdout


# Capture the current Android screen as XML
print("Capturing screen...")
run_adb("shell", "uiautomator", "dump", "/sdcard/window.xml")


# Retrieve the XML from the emulator
print("Retrieving XML...")
xml_data = run_adb("shell", "cat", "/sdcard/window.xml")


# Convert the XML into a searchable structure
root = ET.fromstring(xml_data)


# Find visible fitness classes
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
        fitness_class = {
            "time": texts[0],
            "duration": texts[1],
            "name": texts[2],
            "instructor": texts[3]
        }

        classes.append(fitness_class)


# Display the results
print(f"\nFound {len(classes)} visible classes:\n")

for fitness_class in classes:
    print(fitness_class["time"])
    print(fitness_class["name"])
    print(fitness_class["duration"])
    print(fitness_class["instructor"])
    print("-" * 40)
