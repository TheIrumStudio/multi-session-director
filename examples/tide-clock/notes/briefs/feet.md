# Brief: heights in feet
- Tier: build

## Goal
A walker who thinks in feet can read the height without converting it.

## Read first
- `docs/design.md#Units`

## Owns
- `src/units.py`

## Decided
- Both units are shown, metres first: "4.1 m (13 ft)". No setting.

## Done when
- `python3 src/app.py 4` prints both units, and the tests pass.
- Handoff note at `notes/handoffs/feet.md`, checked with notecheck.py. Do not commit; list the files.
