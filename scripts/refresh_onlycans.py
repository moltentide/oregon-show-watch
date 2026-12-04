
import json
import os
import re
from pathlib import Path

from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

SHEET_ID = os.environ["ONLYCANS_SHEET_ID"]
OUTPUT = Path("onlycans/reviews.json")


def normalize(value):
    return re.sub(r"\s+", " ", str(value).strip()).lower()


def get_rows():
    credentials = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    session = AuthorizedSession(credentials)
    url = (
        f"https://sheets.googleapis.com/v4/spreadsheets/"
        f"{SHEET_ID}/values/Sheet1!A:ZZ"
    )
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return response.json().get("values", [])


def get_value(record, *names):
    for name in names:
        value = record.get(normalize(name), "")
        if value:
            return value.strip()
    return ""


def get_rating(value):
    try:
        number = int(float(value))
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
            header: str(row[i]) if i < len(row) else ""
            for i, header in enumerate(headers)
            if header
        }

        if normalize(record.get("approval status", "")) != "approved":
            continue

        venue = get_value(record, "Venue Name")
        city = get_value(record, "City")

        if not venue or not city:
            continue

        ratings = {
            category: get_rating(get_value(record, category))
            for category in (
                "cleanliness",
                "privacy",
                "accessibility",
                "supplies",
                "functionality",
            )
        }

        reviews.append({
            "approved": True,
            "venue": venue,
            "city": city,
            "ratings": ratings,
            "comment": get_value(record, "Written Review"),
            "displayName": (
                get_value(record, "Display Name (Optional)", "Display Name")
                or "Anonymous"
            ),
            "date": get_value(
                record, "Submission Date", "Submitted at",
                "Submission time", "Submission ID"
            ),
            "photo": "",
        })

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps({"reviews": reviews}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"Published {len(reviews)} approved reviews")


if __name__ == "__main__":
    main()
