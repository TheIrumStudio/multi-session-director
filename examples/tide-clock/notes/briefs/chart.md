# Brief: one-line tide chart
- Tier: build

## Goal
Show the whole day's tides as one line of text.

## Read first
- `docs/design.md#Chart`

## Owns
- `src/chart.py`

## Decided
- Width, characters and the current-hour mark are fixed in the design.

## Done when
- `src/chart.py` draws the line for `TIDES` and the tests pass.
- Handoff note at `notes/handoffs/chart.md`, checked with notecheck.py. Do not commit; list the files.
