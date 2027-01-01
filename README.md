# Halfway Line (working title)

A football match dashboard for fans: the week's fixtures in eleven leagues, a line-up status on each, and a page per match with form, streaks, home and away numbers, past meetings, line-ups and the table.

- `pipeline/update.py` refreshes `data/` from ESPN's public match feed.
- `pipeline/build.py` turns `data/` into `site/data.json`.
- `site/` is the whole website: plain HTML, CSS and JavaScript. Line-ups and live scores load in the visitor's browser.
- `.github/workflows/update.yml` runs both steps six times a day.

Look at it locally: `python -m http.server -d site 8600`, then open http://localhost:8600

Tests: `python -m pytest -q`
