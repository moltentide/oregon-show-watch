
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession


SHEET_ID = os.environ["ONLYCANS_SHEET_ID"]
OUTPUT = Path("onlycans/reviews.json")


def get_rows():
    credentials = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    session = AuthorizedSession(credentials)

    url = f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET_ID}/values/Sheet1!A:ZZ"
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return response.json().get("values", [])


def normalize(text):
    return str(text).strip().lower().replace("_", " ")


def find_value(record, *names):
    for name in names:
        value = record.get(normalize(name), "")
        if value:
            return value
    return ""


def rating(value):
    try:
        number = int(float(str(value).strip()))
        return number if 1 <= number <= 5 else None
    except (ValueError, TypeError):
        return None


def main():
    rows = get_rows()

    if not rows:
        raise RuntimeError("Spreadsheet has no header row")

    headers = [normalize(value) for value in rows[0]]

    if "approval status" not in headers:
        raise RuntimeError("Approval Status column not found")

    reviews = []

    for row in rows[1:]:
        record = {
            header: row[i] if i < len(row) else ""
            for i, header in enumerate(headers)
            if header
        }

        if normalize(record.get("approval status", "")) != "approved":
            continue

        venue = find_value(record, "Venue Name")
        city = find_value(record, "City")

        if not venue or not city:
            continue

        review = {
            "venue": venue,
            "city": city,
            "cleanliness": rating(find_value(record, "Cleanliness")),
            "privacy": rating(find_value(record, "Privacy")),
            "accessibility": rating(find_value(record, "Accessibility")),
            "supplies": rating(find_value(record, "Supplies")),
            "functionality": rating(find_value(record, "Functionality")),
            "review": find_value(record, "Written Review"),
            "name": find_value(record, "Display Name (Optional)", "Display Name") or "Anonymous",
            "date": find_value(record, "Submission Date", "Submitted at", "Submission time"),
            "photo": "",
        }

        reviews.append(review)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(reviews, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"Published {len(reviews)} approved reviews")


if __name__ == "__main__":
    main()
