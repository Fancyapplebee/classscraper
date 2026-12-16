import os
import time
from datetime import datetime
import requests
from bs4 import BeautifulSoup

# --- CONFIGURATION ---
WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "YOUR_DISCORD_WEBHOOK_URL_HERE")
TERM = "202640"  # Spring 2027
TARGET_SUBJECT = "MATH"
TARGET_COURSES = {"260", "285", "290"}  # Linear Algebra, LinAlg+DiffEq, DiffEq
EARLIEST_HOUR = 16  # 16 = 4:00 PM (24-hour format)
CHECK_INTERVAL_SECONDS = 300  # 5 minutes (matches Mt. SAC's ~5 min refresh rate)

# Public Mt. SAC Open Classes endpoint (no authentication required)
URL = f"https://prod8s.mtsac.edu/prod/pw_sigsched.p_oclsonly?term_in={TERM}&sub_in={TARGET_SUBJECT}"

# Track (CRN, seats_available) so you don't get spammed every 5 mins for the same opening
seen_openings = set()


def starts_after_cutoff(start_time_str: str) -> bool:
    """Returns True if class starts at or after EARLIEST_HOUR (4:00 PM), or has no set time (Online)."""
    clean = start_time_str.strip()
    if not clean:
        return True  # Include online/TBA sections just in case
    try:
        dt = datetime.strptime(clean, "%I:%M %p")
        return dt.hour >= EARLIEST_HOUR
    except ValueError:
        return True


def fetch_open_evening_classes() -> list[dict]:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; CourseSeatNotifier/1.0)"}
    resp = requests.get(URL, headers=headers, timeout=20)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    matches = []

    for row in soup.find_all("tr"):
        cols = [td.get_text(" ", strip=True) for td in row.find_all("td")]
        # Expected columns on pw_sigsched.p_oclsonly:
        # [0] Subject, [1] Course Number, [2] CRN, [3] Start Time, [4] End Time,
        # [5] Start Date, [6] End Date, [7] CRS DAYS, [8] ROOM, [9] Division,
        # [10] Instructor, [11] Email, [12] Seats Available
        if len(cols) < 13:
            continue

        subject, course_num, crn = cols[0], cols[1], cols[2]
        if subject != TARGET_SUBJECT or course_num not in TARGET_COURSES:
            continue

        start_time, end_time = cols[3], cols[4]
        if not starts_after_cutoff(start_time):
            continue

        try:
            seats = int(cols[12])
        except ValueError:
            seats = 0

        if seats > 0:
            matches.append({
                "course": f"{subject} {course_num}",
                "crn": crn,
                "days": cols[7] or "Online/TBA",
                "time": f"{start_time} - {end_time}" if start_time else "Online / Async",
                "room": cols[8],
                "instructor": cols[10],
                "seats": seats,
            })

    return matches


def send_discord_alert(openings: list[dict]):
    embeds = []
    for c in openings:
        embeds.append({
            "title": f"🚨 Open Seat: {c['course']} (CRN {c['crn']})",
            "color": 0x2ECC71,
            "fields": [
                {"name": "Seats Available", "value": str(c["seats"]), "inline": True},
                {"name": "Days", "value": c["days"], "inline": True},
                {"name": "Time", "value": c["time"], "inline": True},
                {"name": "Instructor", "value": c["instructor"], "inline": True},
                {"name": "Room", "value": c["room"], "inline": True},
            ],
            "footer": {"text": "Mt. SAC Spring 2027 (Term 202640) • Register via Banner 9"},
        })

    payload = {
        "content": "@everyone **Evening/After-4PM Math Opening Detected!**",
        "embeds": embeds[:10],  # Discord max 10 embeds per message
    }
    r = requests.post(WEBHOOK_URL, json=payload, timeout=15)
    r.raise_for_status()


def main():
    if "YOUR_DISCORD_WEBHOOK_URL" in WEBHOOK_URL:
        raise RuntimeError("Set your DISCORD_WEBHOOK_URL before running.")

    print(f"[{datetime.now():%H:%M:%S}] Watching Mt. SAC {TARGET_SUBJECT} {sorted(TARGET_COURSES)} after {EARLIEST_HOUR}:00...")

    while True:
        try:
            openings = fetch_open_evening_classes()
            new_alerts = []

            for item in openings:
                state_key = (item["crn"], item["seats"])
                if state_key not in seen_openings:
                    seen_openings.add(state_key)
                    new_alerts.append(item)

            if new_alerts:
                print(f"[{datetime.now():%H:%M:%S}] Found {len(new_alerts)} opening(s)! Firing Discord webhook...")
                send_discord_alert(new_alerts)
            else:
                print(f"[{datetime.now():%H:%M:%S}] No new after-4PM openings.")

        except Exception as exc:
            print(f"[{datetime.now():%H:%M:%S}] Check failed: {exc}")

        time.sleep(CHECK_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()