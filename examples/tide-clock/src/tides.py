"""Today's tides for one made-up harbour: (hour, height in metres)."""

TIDES = [(3, 0.4), (9, 4.1), (15, 0.6), (21, 3.9)]


def upcoming(hour):
    return next((tide for tide in TIDES if tide[0] >= hour), TIDES[0])
