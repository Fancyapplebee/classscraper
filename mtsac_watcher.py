import os
import sys
from datetime import datetime
import requests

# --- CONFIGURATION ---
WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")
TERM = "202640"  # Spring 2027
TARGET_SUBJECT = "MATH"
TARGET_COURSES = {"260", "285", "290", "280"}
EARLIEST_HOUR = 16  # 4:00 PM (1600 in 24-hour HHMM format)

BASE_URL = "https://prodrg.mtsac.edu/StudentRegistrationSsb/ssb"


def starts_after_cutoff(begin_time_hhmm: str | None) -> bool:
    """Banner 9 returns beginTime as '1900' for 7:00 PM, or None for Online/TBA."""
    if not begin_time_hhmm:
        return True
    try:
        hour = int(begin_time_hhmm[:2])
        return hour >= EARLIEST_HOUR
    except ValueError:
        return True


def fetch_open_evening_classes() -> list[dict]:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (compatible; CourseSeatNotifier/1.0)"})

    # 1. Establish Banner 9 anonymous session cookie and select Spring 2027 (202640)
    session.get(f"{BASE_URL}/term/termSelection?mode=search", timeout=20).raise_for_status()
    init_resp = session.post(
        f"{BASE_URL}/term/search?mode=search",
        data={"term": TERM},
        timeout=20,
    )
    init_resp.raise_for_status()

    # 2. Fetch all MATH sections for the term
    search_resp = session.get(
        f"{BASE_URL}/searchResults/searchResults",
        params={
            "txt_subject": TARGET_SUBJECT,
            "txt_term": TERM,
            "pageOffset": 0,
            "pageMaxSize": 250,
            "sortColumn": "subjectDescription",
            "sortDirection": "asc",
        },
        timeout=20,
    )
    search_resp.raise_for_status()
    sections = search_resp.json().get("data") or []

    matches = []
    for sec in sections:
        course_num = sec.get("courseNumber", "")
        if course_num not in TARGET_COURSES:
            continue

        seats_avail = sec.get("seatsAvailable") or 0
        wait_avail = sec.get("waitAvailable") or 0
        if seats_avail <= 0 and wait_avail <= 0:
            continue

        meetings = sec.get("meetingsFaculty") or []
        mtg = meetings[0].get("meetingTime", {}) if meetings else {}
        begin_time = mtg.get("beginTime")
        end_time = mtg.get("endTime")

        if not starts_after_cutoff(begin_time):
            continue

        days = "".join(
            day for key, day in [
                ("monday", "M"), ("tuesday", "T"), ("wednesday", "W"),
                ("thursday", "R"), ("friday", "F"), ("saturday", "S")
            ] if mtg.get(key)
        ) or "Online/TBA"

        time_str = f"{begin_time} - {end_time}" if begin_time else "Online / Async"
        faculty = sec.get("faculty") or []
        instructor = faculty[0].get("displayName", "TBA") if faculty else "TBA"
        room = f"{mtg.get('building', '')} {mtg.get('room', '')}".strip() or "TBA"

        matches.append({
            "course": f"{TARGET_SUBJECT} {course_num}",
            "crn": sec.get("courseReferenceNumber", ""),
            "days": days,
            "time": time_str,
            "room": room,
            "instructor": instructor,
            "seats": seats_avail,
            "waitlist": wait_avail,
        })

    return matches


def send_discord_alert(openings: list[dict]):
    embeds = []
    for c in openings:
        embeds.append({
            "title": f"🚨 Opening: {c['course']} (CRN {c['crn']})",
            "color": 0x2ECC71,
            "fields": [
                {"name": "Seats Open", "value": str(c["seats"]), "inline": True},
                {"name": "Waitlist Open", "value": str(c.get("waitlist", 0)), "inline": True},
                {"name": "Days", "value": c["days"], "inline": True},
                {"name": "Time", "value": c["time"], "inline": True},
                {"name": "Instructor", "value": c["instructor"], "inline": True},
                {"name": "Room", "value": c["room"], "inline": True},
            ],
            "footer": {"text": "Mt. SAC Spring 2027 (Term 202640) • Register via Banner 9"},
        })

    payload = {
        "content": "@everyone **Evening/After-4PM Math Seat or Waitlist Opening Detected!**",
        "embeds": embeds[:10],
    }
    r = requests.post(WEBHOOK_URL, json=payload, timeout=15)
    r.raise_for_status()


def main():
    if not WEBHOOK_URL:
        raise RuntimeError("DISCORD_WEBHOOK_URL environment variable is missing.")

    if "--test" in sys.argv:
        print("Sending test Discord alert...")
        send_discord_alert([{
            "course": "MATH 260 (TEST)",
            "crn": "41167",
            "days": "TR",
            "time": "1900 - 2025",
            "room": "61 3414",
            "instructor": "Test Alert",
            "seats": 0,
            "waitlist": 1,
        }])
        print("Test alert sent successfully!")
        return

    print(f"[{datetime.now():%H:%M:%S}] Checking Mt. SAC {TARGET_SUBJECT} {sorted(TARGET_COURSES)} after {EARLIEST_HOUR}:00...")
    openings = fetch_open_evening_classes()

    if openings:
        print(f"[{datetime.now():%H:%M:%S}] Found {len(openings)} opening(s)! Firing Discord webhook...")
        send_discord_alert(openings)
    else:
        print(f"[{datetime.now():%H:%M:%S}] No after-4PM seat or waitlist openings found.")


if __name__ == "__main__":
    main()
