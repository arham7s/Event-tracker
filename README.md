# Startup events: Mumbai and Bengaluru

A tracker of startup, founder, investor and AI events, gathered from Luma, Eventbrite, Meetup, AllEvents and Techsnap.

**Site:** https://arham7s.github.io/Event-tracker/

## Turn on the site (once)

1. Open **Settings → Pages** and set **Source** to **GitHub Actions**.
2. Open **Actions → Update events and publish site → Run workflow**.

## How it updates

`.github/workflows/update.yml` runs at about 7:38 AM and 7:38 PM India time. It runs `scraper/update.py`, saves `data/events.json` and publishes the site. GitHub can start scheduled runs late when it is busy. To update at any other time, use **Run workflow**.

- New events are added, and changed dates, venues and prices are corrected.
- Events are removed two days after they end.
- If a source can't be read, its stored events stay. The `sources` block in `data/events.json` shows what happened.
- Eventbrite currently refuses requests from GitHub (HTTP 405), so its new events only arrive when another source lists them.

## Change things

| To change | Edit |
|---|---|
| Update times | `cron` in `.github/workflows/update.yml` (UTC) |
| Which events are kept or dropped | `KEEP` and `DROP` in `scraper/update.py` |
| The page | `index.html` |

Events you mark as Interested or Going, and events you add on the page, are saved only in your own browser.

## Run it locally

```
python scraper/update.py
python -m unittest discover -s tests
python -m http.server
```
