# Clearsky forecast study: protocol

Written January 1, 2027, before any study data was downloaded or scored. Changes after this date are
listed at the bottom with the reason, so results can't quietly shape the rules.

## Question

Across the continental US, is Clearsky's forecast (the 5-model blend, with and without its
self-correction) more accurate than each public forecast it draws on, and by how much, with an honest
range of uncertainty?

## Forecasts compared

| Name | Source |
|---|---|
| Clearsky, self-correcting | Clearsky blend minus each station's own recent high/low error (30-day half-life, as in the app) |
| Clearsky blend | Plain average of the five models below, hour by hour |
| ECMWF, GFS, NBM, GEM, ICON | Open-Meteo Previous Runs archive: the forecast each model made 1 to 7 days before |

AccuWeather is not part of this study (its terms forbid evaluating it). The official NWS forecast
can't be downloaded for past dates, so it is not in the backfill.

## Stations

- Automated airport stations (ASOS) from the Iowa Environmental Mesonet, in NOAA's nine US climate
  regions: Northeast, Southeast, Ohio Valley, Upper Midwest, Northern Rockies and Plains, South,
  Southwest, Northwest, West.
- Within each region, stations are taken in order of longest record (earliest archive start, then ID),
  skipping any within 160 km of one already chosen, until the region has 10. Selfridge (KMTC) is
  chosen first in the Upper Midwest as the home station.
- The list is produced by code (study/select.py) and saved before any forecast is scored.

## Period and lead times

- One year: January 1 through December 31, 2026 (local days).
- Lead = days between the model run and the forecast day (Open-Meteo "previous day" 1 to 7).
- Primary: 1 to 3 days ahead, pooled. Secondary: 4 to 7 days ahead.

## What is scored (truth = the station's own hourly reports)

| # | Measure | Definition |
|---|---|---|
| P1 | Daytime high | Max hourly temperature 7 AM to 7 PM local; mean absolute error, °F |
| P2 | Overnight low | Min hourly temperature 7 PM the evening before to 8 AM local; mean absolute error, °F |
| P3 | Rain or snow in 12 h | Periods 00–12 and 12–24 UTC; "wet" = 0.01 in or more. Equitable threat score (ETS), with frequency bias reported beside it |
| S1 | Peak gust | Daily max gust; mean absolute error, mph, on days the station reported a gust |

A day or period counts only when at least 10 of 13 daytime hours (high), 11 of 14 night hours (low),
or 10 of 12 hours (rain/snow) have observations and every compared forecast has a value, so every
forecast is scored on exactly the same cases.

## How results are combined

- Each measure is computed per region, then the nine regions are averaged with equal weight, so a
  region with more wet days or more stations doesn't dominate. ETS is computed from each region's
  pooled counts, not averaged per station.
- Frequency bias (forecast wet periods ÷ observed wet periods) is shown next to every ETS, because
  over-forecasting can raise threat scores.

## Significance test

- For each forecast vs Clearsky (self-correcting): the difference in each measure.
- 95% range from a day-block bootstrap: resample calendar days with replacement (all stations and
  regions of a day stay together, because nearby stations share weather), 2,000 times, recompute the
  regional-then-combined measure each time.
- "Clearly better" or "clearly worse" = the 95% range does not include zero. P1 to P3 against the
  five models are the main results (15 comparisons); with a 95% range, about 1 in 20 could flag by
  chance, so a single borderline flag is not treated as a finding.

## Self-correction

The self-correction uses only errors known before each forecast was made (errors from days at least
lead + 1 days earlier), exactly as the app would have had them.

## Rate limits

Open-Meteo's free tier: downloads are spread over several days and stop before the daily limit.
Iowa Environmental Mesonet: one request per station, one at a time.

## Changes after January 1, 2027

(none yet)
