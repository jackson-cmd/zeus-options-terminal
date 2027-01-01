"""The macro dates ZEUS knows by itself, a year ahead. The feeds reach about four weeks.

Typed in from the agencies' own schedules, last checked on CHECKED:

  FOMC        federalreserve.gov/monetarypolicy/fomccalendars.htm
  NFP, CPI    OMB, "Schedule of Release Dates for Principal Federal Economic Indicators for 2027"
              (whitehouse.gov, published every October for the year after)
  PCE, GDP    the same schedule, and bea.gov/news/schedule

Each October add the next year from the new schedule. Months after the last official date are worked
out from the agencies' habits and marked `estimated`; the page says "estimated" next to them.

A date can still move (a government shutdown delayed many in 2025), so a feed's date for the same
release always wins over the one typed in here. See upcoming().
"""
from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

CHECKED = "2026-12-31"

# The day of the decision; the meeting starts the day before. * = with new projections (the dot plot).
_FOMC = ("2027-01-27 2027-03-17* 2027-04-28 2027-06-09* 2027-07-28 2027-09-15* 2027-10-27 2027-11-17* "
         "2028-01-26").split()
_NFP = ("2027-01-08 2027-02-05 2027-03-05 2027-04-02 2027-05-07 2027-06-04 "
        "2027-07-02 2027-08-06 2027-09-03 2027-10-08 2027-11-05 2027-12-03").split()
_CPI = ("2027-01-13 2027-02-11 2027-03-10 2027-04-13 2027-05-12 2027-06-10 "
        "2027-07-14 2027-08-11 2027-09-14 2027-10-14 2027-11-10 2027-12-10").split()
_PCE = ("2027-01-28 2027-02-25 2027-03-31 2027-04-29 2027-05-27 2027-06-25 "
        "2027-07-29 2027-08-25 2027-09-30 2027-10-28 2027-11-24 2027-12-22").split()
_GDP = "2027-01-28 2027-04-29 2027-07-29 2027-10-28".split()      # the advance estimates

_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_NY = ZoneInfo("America/New_York")

# What a feed calls the same release. FOMC day 1 and triple witching are in no feed.
_FEED_TITLES = (("NFP", r"non ?farm pay"), ("CPI", r"\binflation rate|^cpi\b|consumer price index"),
                ("PCE", r"\bpce\b"), ("FOMC", r"interest rate"), ("GDP", r"\bgdp\b.*\badv"))
_SAME_RELEASE_DAYS = 14      # monthly releases are at least 25 days apart


def market_today(now: dt.datetime | None = None) -> dt.date:
    """The day the calendar stands on. A US day is over when it is over both here and in New York:
    at 00:30 in Shanghai Wall Street still trades yesterday's date and its after-close reports are
    still to come, and at 23:30 in Chicago today is still today."""
    now = now or dt.datetime.now(dt.timezone.utc)
    return min(now.astimezone().date(), now.astimezone(_NY).date())


def _is_trading_day(day: dt.date) -> bool:
    try:
        from eod_crawler.market_calendar import is_trading_day
        return is_trading_day(day)
    except ImportError:
        return day.weekday() < 5


def _triple_witching(year: int, month: int) -> dt.date:
    """The third Friday, or the Thursday before when the market is closed (June 18, 2027)."""
    first = dt.date(year, month, 1)
    day = first + dt.timedelta(days=(4 - first.weekday()) % 7 + 14)
    return day if _is_trading_day(day) else day - dt.timedelta(days=1)


def _usual_day(kind: str, year: int, month: int) -> dt.date:
    """Where the agency normally puts a release, for months without an official date."""
    if kind == "NFP":        # BLS: the third Friday after the week with the 12th of the month before
        ref = dt.date(year, month, 1) - dt.timedelta(days=1)
        ref = ref.replace(day=12)
        saturday = ref + dt.timedelta(days=(5 - ref.weekday()) % 7)
        day = saturday + dt.timedelta(days=20)
        return day if _is_trading_day(day) or day.day > 1 else day + dt.timedelta(days=7)
    day = dt.date(year, month, 12 if kind == "CPI" else 28)
    while not _is_trading_day(day):
        day -= dt.timedelta(days=1)
    return day


def _period(kind: str, day: dt.date) -> tuple[str, str]:
    """What the release is about, in English and Chinese: the month before, or the quarter that ended."""
    last = day.replace(day=1) - dt.timedelta(days=1)
    if kind == "GDP":
        q = (last.month + 2) // 3
        return f"Q{q} {last.year} GDP advance", f"GDP 初值（{last.year} 年第 {q} 季度）"
    zh = {"NFP": "非农就业", "CPI": "CPI 通胀", "PCE": "PCE 物价"}[kind]
    return f"{kind} {_MONTHS[last.month - 1]} {last.year}", f"{zh}（{last.year} 年 {last.month} 月）"


def _row(day, kind, name, name_zh, tier, time, estimated=False) -> dict:
    return {"date": day.isoformat(), "type": kind, "name": name, "name_zh": name_zh, "tier": tier,
            "time": time, "estimated": estimated}


def scheduled(start: dt.date, end: dt.date) -> list[dict]:
    """Every release from start to end (both included), official dates first, usual days after them."""
    out = []
    for text in _FOMC:
        day = dt.date.fromisoformat(text.rstrip("*"))
        dots = text.endswith("*")
        out.append(_row(day - dt.timedelta(days=1), "FOMC", "FOMC Day 1", "FOMC 第一天", 1, ""))
        out.append(_row(day, "FOMC", "FOMC Day 2 + dot plot + press conference" if dots else "FOMC Day 2 + press conference",
                        "FOMC 利率决议、点阵图和记者会" if dots else "FOMC 利率决议和记者会", 1, "14:00"))
    for kind, dates in (("NFP", _NFP), ("CPI", _CPI), ("PCE", _PCE), ("GDP", _GDP)):
        for text in dates:
            day = dt.date.fromisoformat(text)
            out.append(_row(day, kind, *_period(kind, day), 1, "08:30"))
        last = dt.date.fromisoformat(dates[-1])
        year, month = last.year, last.month
        while (year, month) < (end.year, end.month):
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
            if kind == "GDP" and month not in (1, 4, 7, 10):
                continue
            day = _usual_day(kind, year, month)
            out.append(_row(day, kind, *_period(kind, day), 1, "08:30", estimated=True))
    for year in range(start.year, end.year + 1):
        for month in (3, 6, 9, 12):
            out.append(_row(_triple_witching(year, month), "TripleWit", f"Triple Witching {_MONTHS[month - 1]}",
                            f"三巫日（{month} 月）", 2, "16:00"))
    keep = [r for r in out if start.isoformat() <= r["date"] <= end.isoformat()]
    return sorted(keep, key=lambda r: (r["date"], r["time"], r["type"]))


def feed_type(title: str) -> str | None:
    for kind, pattern in _FEED_TITLES:
        if re.search(pattern, title or "", re.I):
            return kind
    return None


def upcoming(start: dt.date, end: dt.date, feed=()) -> list[dict]:
    """scheduled(), corrected by the rows of a live feed. `in_feed` says that the feed has the release
    (the calendar then shows the feed's rows, which carry the figures). A date the feed covers but
    does not confirm is marked estimated."""
    have: dict[str, list[dict]] = {}
    for row in feed or ():
        kind = feed_type(row.get("title"))
        if kind and row.get("date"):
            have.setdefault(kind, []).append(row)
    horizon = max((r["date"] for rows in have.values() for r in rows), default="")
    near = dt.timedelta(days=_SAME_RELEASE_DAYS)
    out = []
    for ev in scheduled(start - near, end + near):
        ev["in_feed"] = False
        day = dt.date.fromisoformat(ev["date"])
        first_day = ev["name"] == "FOMC Day 1"
        target = day + dt.timedelta(days=1) if first_day else day
        rows = [r for r in have.get(ev["type"], ())
                if abs(dt.date.fromisoformat(r["date"]) - target) <= near]
        if rows:
            hit = min(rows, key=lambda r: abs(dt.date.fromisoformat(r["date"]) - target))
            moved = dt.date.fromisoformat(hit["date"]) - target
            ev["date"] = (day + moved).isoformat()
            ev["estimated"] = False
            if not first_day:
                ev["in_feed"] = True
                ev["time"] = hit.get("time_local") or ev["time"]
        elif ev["type"] != "TripleWit" and target.isoformat() <= horizon:
            ev["estimated"] = True
        if start.isoformat() <= ev["date"] <= end.isoformat():
            out.append(ev)
    return sorted(out, key=lambda r: (r["date"], r["time"], r["type"]))
