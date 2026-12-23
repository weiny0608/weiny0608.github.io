"""Read only the public market fields. Never persist source responses or credentials."""
import calendar
import html
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
MAIN = "1czITJdQ-NGsymNMc9DB2M1Enmxopg644XQb9_seGph8"
LIVE = "14F4q5WvvjQRlGSSDcnK7QWBTxDZkT51RzN0bXo5vRYk"
FED = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
TREASURY = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value="
NY = ZoneInfo("America/New_York")
TW = ZoneInfo("Asia/Taipei")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def sheets_values(sheet, ranges, token):
    if not token:
        raise PermissionError("credential unavailable")
    params = urllib.parse.urlencode([("ranges", "'Untitled'!" + part) for part in ranges])
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet}/values:batchGet?{params}&valueRenderOption=FORMATTED_VALUE"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    with urllib.request.build_opener(NoRedirect).open(req, timeout=18) as resp:
        payload = json.load(resp)
    if payload.get("spreadsheetId") != sheet or len(payload["valueRanges"]) != len(ranges):
        raise ValueError("unexpected spreadsheet")
    return [part["values"] for part in payload["valueRanges"]]


def main_sheet(read, symbols, today):
    # Only B1, ticker and formatted date. No free text or investment notes.
    top, tickers, dates = read(MAIN, ["A1:B1", "B5:B36", "F5:F36"])
    if (top[0][0] != "Data Baseline Date" or tickers[0] != ["代號"]
            or dates[0] != ["下次財報日"] or len(tickers) != 32 or len(dates) != len(tickers)):
        raise ValueError("main sheet schema")
    baseline = date.fromisoformat(str(top[0][1])[:10])
    if not today - timedelta(days=7) <= baseline <= today:
        raise ValueError("stale baseline")
    records = {}
    for ticker, row in zip(tickers[1:], dates[1:]):
        key = ticker[0]
        if key not in symbols or key in records:
            raise ValueError("unrecognized ticker")
        day = date.fromisoformat(row[0])
        if abs((day - today).days) > 180:
            raise ValueError("invalid calendar range")
        records[key] = day.isoformat()
    if not any(d >= today.isoformat() for d in records.values()):
        raise ValueError("no upcoming dates")
    return {"baseline": baseline.isoformat(), "dates": records}


def prices_sheet(read, symbols):
    names, values = read(LIVE, ["A1:A95", "C1:F95"])
    if names[0] != ["代號"] or values[0][:4] != ["最新現價", "單日漲跌幅(%)", "52週高點", "52週低點"]:
        raise ValueError("quotes sheet schema")
    quotes = {}
    for name, row in zip(names[1:], values[1:]):
        if not name or name[0] not in symbols or not row:
            continue
        try:
            price, change, high, low = [float(str(x).replace(",", "")) for x in row[:4]]
        except (TypeError, ValueError):
            continue
        if (0 < price < 1e6 and -100 <= change <= 1000 and 0 < low <= high < 1e6):
            quotes[name[0]] = dict(price=round(price, 2), chgPct=round(change, 2),
                                   high52=round(high, 2), low52=round(low, 2))
    if len(quotes) < max(1, int(len(symbols) * .8)):
        raise ValueError("incomplete prices")
    return quotes


def parse_treasury(doc, today):
    points = {}
    for item in ET.fromstring(doc).iterfind(".//{*}properties"):
        raw = item.findtext("{*}NEW_DATE") or item.findtext("{*}RECORD_DATE")
        value = item.findtext("{*}BC_10YEAR")
        if not raw or not value:
            continue
        day, rate = date.fromisoformat(raw[:10]), float(value)
        if day <= today and 0 < rate < 25:
            points[day.isoformat()] = round(rate, 3)
    return points


def treasury_history(read, today):
    data = parse_treasury(read(TREASURY + str(today.year)), today)
    if len(data) < 22 and today.month <= 2:
        data.update(parse_treasury(read(TREASURY + str(today.year - 1)), today))
    if len(data) < 15 or max(data) < (today - timedelta(days=7)).isoformat():
        raise ValueError("stale Treasury curve")
    return [{"date": d, "rate": data[d]} for d in sorted(data)[-22:]]


def fed_calendar(doc, today):
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", doc)).split())
    headings = list(re.finditer(r"\b(20\d\d)\s+FOMC Meetings\b", text, re.I))
    months = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
    months.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
    pattern = r"\b([a-zA-Z]{3,9})\s+\d{1,2}\s*[-–—]\s*(\d{1,2})\b"
    upcoming = set()
    for i, heading in enumerate(headings):
        year = int(heading[1])
        if year not in (today.year, today.year + 1):
            continue
        section = text[heading.end():headings[i+1].start() if i+1 < len(headings) else None]
        section = re.split(r"Note:|Back to top|\* Meeting associated", section, flags=re.I)[0]
        for match in re.finditer(pattern, section):
            month = months.get(match[1].lower())
            if not month or re.match(r"\s*\*?\s*Monetary Policy Strategy Meeting", section[match.end():], re.I):
                continue
            d = date(year, month, int(match[2]))
            if today <= d <= today + timedelta(days=90):
                upcoming.add(d)
    if not upcoming:
        raise ValueError("Fed calendar unavailable")
    return min(upcoming).isoformat()


def save(path, value):
    raw = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == raw:
        return
    tmp = path.with_suffix(".tmp")
    tmp.write_text(raw, encoding="utf-8")
    tmp.replace(path)


def sync_sources(now, read, macro, token, root=ROOT, fetch=sheets_values, official_only=False):
    today = now.astimezone(NY).date()
    stamp = now.astimezone(TW).isoformat(timespec="seconds")
    hp, sp = root / "earnings_hub.json", root / "sync_health.json"
    hub = json.loads(hp.read_text(encoding="utf-8"))
    state = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {"sources": {}}
    sources = state["sources"]
    failures = []
    def attempt(key, task):
        record = {"attemptAt": stamp, "lastSuccessAt": sources.get(key, {}).get("lastSuccessAt")}
        sources[key] = record
        try:
            result = task()
        except Exception as exc:
            # HTTP bodies, URLs, credentials and arbitrary cell values are never logged.
            reason = f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
            record.update(status="error", error=reason)
            failures.append(key)
            print(f"::error::{key} failed ({reason}). Preserving previous data.")
            return None
        record.update(status="ok", lastSuccessAt=stamp)
        print(f"{key}: verified")
        return result

    symbols = set(hub["earningsDates"])
    if not official_only:
        def private(sheet, ranges):
            return fetch(sheet, ranges, token)
        def calendar_update():
            main = main_sheet(private, symbols, today)
            if main["baseline"] < str(hub.get("baselineDate", ""))[:10]:
                raise ValueError("calendar rollback")
            return main
        main = attempt("calendar", calendar_update)
        quotes = attempt("liveQuotes", lambda: prices_sheet(private, symbols))
        if quotes:
            state["quotes"] = quotes
    else:
        main = None

    def curve_update():
        curve = treasury_history(read, today)
        if state.get("treasury") and state["treasury"][-1]["date"] > curve[-1]["date"]:
            raise ValueError("curve rollback")
        return curve

    curve = attempt("treasury", curve_update)
    if curve:
        state["treasury"] = curve
    meeting = attempt("fed", lambda: fed_calendar(read(FED), today))
    if meeting:
        state["nextMeeting"] = meeting

    # Cache official sources independently. Never retime earnings on a Sheets failure.
    if main:
        hub.update(baselineDate=main["baseline"], source="Google Sheets calendar (estimates) / US Treasury / Federal Reserve")
        hub["earningsDates"].update(main["dates"])
        hub["sheetSymbols"] = sorted(main["dates"])
        if meeting:
            hub["fomcNextMeeting"] = meeting
        if curve:
            hub.update(us10yYield=curve[-1]["rate"], us10yDate=curve[-1]["date"])
        old = json.loads(hp.read_text(encoding="utf-8"))
        if hub != old:
            hub["updatedAt"] = stamp
            save(hp, hub)

    attempt("macro", lambda: macro(now))
    save(sp, state)
    if failures:
        raise SystemExit("Unverified sources: " + ", ".join(failures))
