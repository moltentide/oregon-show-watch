
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import requests
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

SHEET_ID = os.environ["ONLYCANS_SHEET_ID"]
OUTPUT = Path("onlycans/reviews.json")
PHOTO_DIR = Path("onlycans/photos")
MAX_PHOTO_BYTES = 8 * 1024 * 1024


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


def download_photo(url):
    if not url:
        return ""

    parsed = urlparse(url)

    # Only accept Tally's expected storage domain.
    if parsed.scheme != "https" or parsed.hostname != "storage.tally.so":
        print("Skipping unexpected photo URL")
        return ""

    try:
        response = requests.get(
            url,
            timeout=30,
            stream=True,
            allow_redirects=False,
        )
        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).split(";")[0].lower()

        extensions = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
        }

        if content_type not in extensions:
            print("Skipping unsupported photo type")
            return ""

        data = bytearray()

        for chunk in response.iter_content(65536):
            data.extend(chunk)

            if len(data) > MAX_PHOTO_BYTES:
                print("Skipping oversized photo")
                return ""

        # Verify the file signature.
        raw = bytes(data)

        if content_type == "image/jpeg" and not raw.startswith(b"\xff\xd8\xff"):
            return ""

        if content_type == "image/png" and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            return ""

        if content_type == "image/webp" and not (
            raw.startswith(b"RIFF") and raw[8:12] == b"WEBP"
        ):
            return ""

        digest = hashlib.sha256(raw).hexdigest()[:24]
        filename = digest + extensions[content_type]

        PHOTO_DIR.mkdir(parents=True, exist_ok=True)
        destination = PHOTO_DIR / filename

        if not destination.exists():
            destination.write_bytes(raw)

        return f"./photos/{filename}"

    except requests.RequestException as exc:
        print(f"Photo download failed: {type(exc).__name__}")
        return ""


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

        photo_url = get_value(record, "Bathroom Photo")
        photo_path = download_photo(photo_url)

        reviews.append({
            "approved": True,
            "venue": venue,
            "city": city,
            "ratings": ratings,
            "comment": get_value(record, "Written Review"),
            "displayName": (
                get_value(
                    record,
                    "Display Name (Optional)",
                    "Display Name",
                )
                or "Anonymous"
            ),
            "date": get_value(
                record,
                "Submission Date",
                "Submitted at",
                "Submission time",
            ),
            "photo": photo_path,
        })
    # Remove photos no longer referenced by approved reviews.
    active_photos = {
        Path(review["photo"]).name
        for review in reviews
        if review.get("photo")
    }

    if PHOTO_DIR.exists():
        for photo in PHOTO_DIR.iterdir():
            if photo.is_file() and photo.suffix.lower() in {
                ".jpg", ".jpeg", ".png", ".webp"
            }:
                if photo.name not in active_photos:
                    photo.unlink()
                    print(f"Removed unapproved photo: {photo.name}")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(
            {"reviews": reviews},
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print(f"Published {len(reviews)} approved reviews")


if __name__ == "__main__":
    main()
