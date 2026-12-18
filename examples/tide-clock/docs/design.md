# Tide Clock design

## Who it is for
People who walk on a beach that disappears twice a day. They look at it once, outdoors, with cold
hands. The answer must be readable in two seconds.

## Data
Times come from a table per harbour, kept in `src/tides.py`. A table covers one day. Heights are
stored in metres with one decimal. Nothing is downloaded while the program runs, because the beach
has no signal.

## Units
Heights are stored in metres and converted only when printed. Feet are rounded to a whole number.
Metres keep one decimal. The unit is always written after the number.

## Chart
One line of text, 24 characters wide, one character per hour. High water is `#`, low water is `_`,
and the hours between are `-`. The current hour is marked underneath with `^`.

## Alarm
Not designed yet. Open question: should it warn before high water, or before the path floods, which
differs per harbour?

## Languages
English only for now. Keep the sentences in one place so that they can be translated later.
