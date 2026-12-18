import sys

from tides import upcoming
from units import height


def line(hour):
    at, metres = upcoming(hour)
    return f"Next tide at {at:02d}:00, {height(metres)}"


if __name__ == "__main__":
    print(line(int(sys.argv[1]) if len(sys.argv) > 1 else 0))
