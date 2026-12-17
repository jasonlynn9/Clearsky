# Clearsky

Personal weather app (`index.html`, installable from GitHub Pages) plus a forecast history job
that scores each forecast source against what actually happened.

## One-time setup

1. Create a **public** GitHub repository named `clearsky` and upload everything in this folder
   (keep the `.github` and `.nojekyll` files; they are hidden on a Mac, press Cmd+Shift+. in Finder to see them).
2. Settings > Pages: Source "Deploy from a branch", branch `main`, folder `/ (root)`. The app is then at
   `https://YOURNAME.github.io/clearsky/`.
3. Settings > Actions > General > Workflow permissions: choose **Read and write permissions**.
4. Optional but polite: Settings > Secrets and variables > Actions > Variables > New variable
   `WX_USER_AGENT` = `Clearsky/0.1 (you@example.com)`. MET Norway and the NWS ask for a contact.
5. Actions tab > "Forecast history (backfill)" > Run workflow (default 365 days, about 30 to 60 minutes).
   To go further back, enter a start date such as `2024-01-01` (the model archive begins there).
6. Actions tab > "Local climate (weekly)" > Run workflow once for the Climate page.
7. After that, "Forecast history (daily)" runs at about 6:23 AM and 6:23 PM Eastern and
   "Local climate" every Monday.

In the app: Settings > Testing and validation. On GitHub Pages it finds the data on its own.
In the Android app, paste `https://YOURNAME.github.io/clearsky/data/` into "Forecast history data address".

## What is collected

| What | Source | History |
|---|---|---|
| Hourly weather at Selfridge (MTC) and Detroit Metro (DTW) | Iowa Environmental Mesonet ASOS archive | full backfill |
| Hourly radar-and-gauge rainfall at home, MTC, DTW | NCEP Stage IV via IEM | full backfill |
| Daily snowfall and precipitation near Macomb | CoCoRaHS and co-op reports via RCC-ACIS | full backfill |
| Model forecasts 0 to 7 days ahead (best match, ECMWF, GFS, NBM, GEM, ICON) | Open-Meteo Previous Runs API | from Jan 2024 |
| NWS official forecast for Mt. Clemens and Romulus | Point Forecast Matrix (PFMDTX), IEM text archive | full backfill |
| NWS app forecast (gridpoint) and MET Norway | saved twice a day by the job | from setup onward |

| Long-term climate: Macomb County monthly since 1895 | NOAA nClimGrid (Climate at a Glance) | weekly |
| Daily records at Selfridge (since 1896) and Detroit (since 1874) | RCC-ACIS | weekly |
| Global temperature since 1850 | NOAA Climate at a Glance | weekly |

The scorer also builds "Clearsky blend", the plain average of the ECMWF, GFS, NBM, GEM and ICON forecasts.

Output: `data/scores/summary.json` (scoreboard), `data/scores/days/YYYY-MM.json` (day replays).

## Run locally

```
python3 tests/test_parsers.py
python3 -m wxhist backfill --days 30
python3 -m wxhist score
```

Stations, models and the CoCoRaHS search box are in `wxhist/config.py`.
