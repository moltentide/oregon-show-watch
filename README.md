# Oregon Show Watch — starter kit

A small, mobile-first event bulletin for the 24 selected venues in Eugene, Portland and Bend. It is designed for a once-daily refresh, no push notifications, and no paid services.

## What is included

- `index.html` — the phone-friendly bulletin interface, with city, venue and text filters.
- `data/venues.json` — the fixed list of 24 venues.
- `scripts/refresh.py` — the daily collector.
- `.github/workflows/refresh.yml` — a scheduled GitHub Actions job.

## Important coverage note

This is a **starter implementation, not a deployed or fully verified production scraper**. The source landscape is uneven:

- Portland: Portland Has Things publishes open JSON/RSS/iCalendar feeds. The collector uses its JSON feed and filters to the 10 selected Portland venues.
- Bend: All Things Bend publishes an iCalendar feed. The collector reads its all-events feed and filters to the six selected Bend venues.
- Eugene: Rain Or Shows has venue pages for WOW Hall, McDonald Theatre and Cuthbert Amphitheater. The collector imports only structured `Event` data when the pages expose it. The other five Eugene venues are listed in the site but need dedicated source adapters before coverage can be called complete.

The site will show source errors in its status notice. **Do not assume a quiet calendar means there are no shows** until the source coverage is verified. The official venue links in `data/venues.json` are there for manual checking and for future adapters.

## Deploy for free with GitHub Pages

1. Create a GitHub account if you do not already have one.
2. Create a **public** repository named `oregon-show-watch`.
3. Upload the contents of this folder to the repository root (not the ZIP itself).
4. In the repository, open **Settings → Pages**.
5. Under **Build and deployment**, choose **Deploy from a branch**, select `main` and `/ (root)`, then Save.
6. Open **Actions**, choose **Refresh Oregon show listings**, and run it once with **Run workflow**.
7. After it completes, open the Pages URL shown in Settings → Pages. Bookmark it on your phone.

The GitHub Actions schedule refreshes the data daily. Scheduled jobs can start later than their scheduled time; use the manual workflow button if you want to refresh immediately.

## Local preview

Open `index.html` in a browser. It will show the setup message until `data/events.json` exists. To run the collector locally:

```bash
python -m pip install requests beautifulsoup4 icalendar
python scripts/refresh.py
```

Then serve the folder with any static web server, for example:

```bash
python -m http.server 8000
```

Visit `http://localhost:8000`.

## Cost and privacy

- GitHub Pages is free for public repositories.
- GitHub Actions usage is free within the applicable free-tier limits for public repositories.
- No database, account system, analytics, push notifications or paid scraper is included.
- A public repository means the source code and venue list are public. The event data is public event information.
- No custom domain is required.

## Next development step

Before relying on it, test the daily workflow and complete the five remaining Eugene venue adapters. Then validate venue-name matching and duplicate handling against the original calendars. The project intentionally avoids inventing dates, prices or ticket links.
