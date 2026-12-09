import re
from datetime import date

_TITLE_RE = re.compile(r"^Itinerary&Tally\((.*)\)\s*$")
_DATE = r"(\d{4})[./](\d{1,2})[./](\d{1,2})"
_RANGE_RE = re.compile(_DATE + r"\s*[-–—~]\s*" + _DATE)
_TTL_RE = re.compile(r"TTL\s*(\d+)\s*天")


def split_title(title):
    m = _TITLE_RE.match(title.strip())
    if not m:
        return None
    inner = m.group(1)
    if "," not in inner:
        return None
    place, dates = inner.rsplit(",", 1)
    return place.strip(), dates.strip()


def parse_date_range(text):
    m = _RANGE_RE.search(text)
    if not m:
        return None
    try:
        return (date(int(m.group(1)), int(m.group(2)), int(m.group(3))),
                date(int(m.group(4)), int(m.group(5)), int(m.group(6))))
    except ValueError:
        return None


def slugify(place):
    return re.sub(r"[^a-z0-9]+", "-", place.lower()).strip("-")


def days_from_body(enml):
    m = _TTL_RE.search(enml)
    return int(m.group(1)) if m else None


def format_dates(start, end, fallback):
    if start is None or end is None:
        return fallback
    return f"{start.year}/{start.month}/{start.day} – {end.year}/{end.month}/{end.day}"