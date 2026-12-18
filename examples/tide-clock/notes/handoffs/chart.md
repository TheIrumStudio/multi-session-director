# Handoff: one-line tide chart
- Status: confirmed
- Open decisions: 1
- Child sessions: none
- Archive: ready

## Done
- `src/chart.py` draws one character per hour.

## Evidence
| Item | Where it is | What uses it | Seen in |
|---|---|---|---|
| chart line | src/chart.py:6 | - | looked right when I called it by hand |

## Files to commit
- `src/chart.py`

## Not verified
- none

## Decisions
- Should the app print the chart by default, or only when asked? Recommend by default: the goal is one look.

## Next
- Call it from `src/app.py` once that is decided.
