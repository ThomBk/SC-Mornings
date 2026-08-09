# Hotel Morning-Ops Report — Bed Planning, Housekeeping & Early Check-In Automation

A small Python tool that turns three raw Opera Cloud PMS exports into the
numbers a hotel duty manager actually needs for the morning meeting: which
rooms need converting between king and twin beds, which long-stay guests are
due a complimentary clean, which early check-ins can actually be honoured,
and how today's group arrivals break down — all as one clean PDF.

Covers the hotel's full 340-room inventory across all six room types
(S2A, S3, S3A, S4, 1B4T, 1B4AT) — bed-type conversion only applies to the
two switchable types (S3, 1B4T), but longstay cleaning and group arrivals
apply hotel-wide, and the sample data exercises all six.

## Why this exists

At a city-centre hotel with switchable king/twin rooms, every morning
involves the same manual work: cross-checking arrivals against departures,
working out how many rooms need their bed base converted, chasing down
which long-stay guests are owed a cleaning, and figuring out whether an
early check-in request can actually be honoured given what's checking out
that day. It's exactly the kind of repetitive, rule-based, cross-referencing
work that's easy to get wrong by hand and well suited to being automated.

This project grew out of doing that calculation for real, against real
(now-anonymised) hotel data, and along the way it caught two genuine
problems a manual process had missed: a room-type overbooking, and a guest
with an accidental duplicate booking. Those are exactly the kind of results
worth catching before the morning meeting, not after.

## What it does

Given three Opera Cloud "Delimited Data" exports — **Arrivals**,
**Departures**, and **In-House** — the tool produces:

1. **Bed-type planning** — for each switchable room type, how many arrivals
   need a King vs a Twin room, how many can be resolved from existing stock,
   how many bed-base conversions are actually needed, and whether the hotel
   is short on rooms for that type today (an overbooking flag).
2. **Longstay complimentary cleaning schedule** — guests staying 7+ nights
   get a complimentary clean on day 4, then every 7 days after. The tool
   works out who's due today from arrival/departure dates alone.
3. **Early check-in room suggestions** — matches guests who've paid for a
   10 AM or 12 PM early check-in against rooms that are actually able to be
   ready in time (a 10 AM request can only draw from rooms that are already
   vacant; a 12 PM request can also draw from rooms freed by today's
   checkouts).
4. **Group arrivals summary** — rooms arriving today grouped by block code,
   room type, and bed preference.

...and prints all four as a single formatted PDF, ready to hand out.

## A real data-integrity problem this handles

Opera's delimited exports have a quirk: if a field (a company name, an
address, a comment) contains an embedded line break, the export silently
splits that guest record across two physical lines. Read naively, every
column after the break shifts — and you get *wrong numbers with no error
message*. `data_integrity.py` detects and repairs this automatically before
any calculation runs, rather than assuming the export is clean.

## Continuous Integration

Every push and pull request to `main` automatically runs the full pipeline against the sample data and checks the results against known-correct numbers — not just "did it run without crashing." See `.github/workflows/ci.yml` and `tests/test_pipeline.py`.

This exists because several real bugs shipped silently during development — a King/Twin conversion-accounting error, an early-check-in scope bug, a floor-parsing bug — and none of them crashed. Each one produced a plausible-looking wrong number instead. A test that only checks "did it run" would have missed all three; these tests check the actual numbers the pipeline is supposed to produce.

## Project layout

```
hotel_config.py       Room inventory, floor/twin-king rules, package codes
data_integrity.py      Loads exports, repairs line-break row corruption
analysis.py             Bed planning, longstay cleaning, early check-in, groups
report_pdf.py            Builds the printed PDF pack
run_daily_report.py       CLI entry point
sample_data/               Fictional sample exports (safe to share/commit)
tests/test_pipeline.py     Regression tests, checked on every push (see CI above)
.github/workflows/ci.yml   GitHub Actions workflow that runs the tests automatically
```

## Running it

```bash
pip install -r requirements.txt

python run_daily_report.py \
  --arrivals sample_data/sample_arrivals.txt \
  --departures sample_data/sample_departures.txt \
  --inhouse sample_data/sample_inhouse.txt \
  --date 26/07/26 \
  --out output/morning_meeting_pack.pdf
```

This runs against the included **fictional sample data** (see below) and
produces `output/morning_meeting_pack.pdf`.

To run it against a real property, replace the room lists in
`hotel_config.py` with your own inventory, export the three Opera reports
as tab-delimited "Delimited Data" files, and point the same command at them.

## Sample data

`sample_data/` contains a small, entirely fictional dataset (made-up names,
made-up confirmation numbers) built to exercise every code path across the
**full 340-room inventory** spanning all six room types the hotel has
(S2A, S3, S3A, S4, 1B4T, 1B4AT):

- a room-type overbooking (more 1B4T arrivals than available 1B4T rooms)
- a duplicate booking under the same guest name
- longstay guests in four different room types (S3, 1B4T, S3A, S4), landing
  on different points of the 7-day cleaning cycle -- proving the cleaning
  policy applies hotel-wide, not just to the two switchable room types
- both early check-in time slots
- two group bookings spanning different room types
- realistic overall occupancy (~85-90%) via generated filler guests with
  short (under 7-night) stays, so the hotel looks genuinely busy without
  diluting the specific scenarios above

**Real Opera exports contain guest PII (names, confirmation numbers,
addresses) and should never be committed to this or any public repo.** Keep
real exports in an untracked local folder (see `.gitignore`).

## What I'd build next

- A room-description audit: diff Opera's configured room description
  against the actual physical room setup, to catch labelling errors.
- A packages/purchase-level feed for paid (as opposed to complimentary)
  cleanings — the current data only supports the complimentary longstay
  schedule, since there's no report yet showing exactly when a paid
  cleaning was booked for.

## Background

Built while working through a real duty-manager workflow at a Dublin hotel,
using Claude to design the allocation rules, catch a real data-corruption
bug in the export format, and iterate the logic against real (now
anonymised) data until the numbers were verifiably correct.
