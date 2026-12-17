#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub Actions 雲端全自動同步引擎 (Zero-Mac Dependency)
每日由 GitHub 官方雲端伺服器直接連線讀取：
1. 主估值試算表 (1czITJdQ-NGsymNMc9DB2M1Enmxopg644XQb9_seGph8) B1:B4 與 A6:O36
2. LiveQuotes 雲端即時股價中樞 (14F4q5WvvjQRlGSSDcnK7QWBTxDZkT51RzN0bXo5vRYk)
3. St. Louis Fed FRED 官方公開數據端點與 BEA/BLS/ADP 官方發布排程表
自動更新 earnings_hub.json、macro_indicators.json、livequotes_hub.js、index.html 與 nasdaq/index.html，
確保個人 Mac 休眠或關機時，六大總經指標數值、發布日與下期排程仍 100% 即時推進。
"""
import argparse
import calendar
import html
import json
import math
import os
import re
import subprocess
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timezone, timedelta
from zoneinfo import ZoneInfo

MAIN_SHEET_ID = "1czITJdQ-NGsymNMc9DB2M1Enmxopg644XQb9_seGph8"
LIVE_SHEET_ID = "14F4q5WvvjQRlGSSDcnK7QWBTxDZkT51RzN0bXo5vRYk"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EARNINGS_JSON_PATH = os.path.join(BASE_DIR, "earnings_hub.json")
MACRO_JSON_PATH = os.path.join(BASE_DIR, "macro_indicators.json")
LIVEQUOTES_JS_PATH = os.path.join(BASE_DIR, "livequotes_hub.js")

OFFICIAL_RELEASE_SCHEDULES = {
    "core_pce": [
        "2026-09-30", "2026-10-29", "2026-11-25", "2026-12-23",
        "2027-01-29", "2027-02-26", "2027-03-26", "2027-04-30",
        "2027-05-28", "2027-06-25"
    ],
    "headline_pce": [
        "2026-09-30", "2026-10-29", "2026-11-25", "2026-12-23",
        "2027-01-29", "2027-02-26", "2027-03-26", "2027-04-30",
        "2027-05-28", "2027-06-25"
    ],
    "nfp": [
        "2026-10-02", "2026-11-06", "2026-12-04", "2027-01-08",
        "2027-02-05", "2027-03-05", "2027-04-02", "2027-05-07",
        "2027-06-04"
    ],
    "adp": [
        "2026-09-30", "2026-11-04", "2026-12-02", "2027-01-06",
        "2027-02-03", "2027-03-03", "2027-04-01", "2027-05-05",
        "2027-06-02"
    ],
    "unrate": [
        "2026-10-02", "2026-11-06", "2026-12-04", "2027-01-08",
        "2027-02-05", "2027-03-05", "2027-04-02", "2027-05-07",
        "2027-06-04"
    ],
    "ppi": [
        "2026-10-15", "2026-11-13", "2026-12-15", "2027-01-14",
        "2027-02-12", "2027-03-12", "2027-04-14", "2027-05-13",
        "2027-06-11"
    ],
}


def fetch_gviz_json(sheet_id, sheet_name=None):
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:json"
    if sheet_name:
        url += f"&sheet={urllib.parse.quote(sheet_name)}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        text = resp.read().decode("utf-8")
    match = re.search(r"google\.visualization\.Query\.setResponse\(([\s\S]+)\);?", text)
    if not match:
        raise ValueError(f"Invalid gviz response from {sheet_id}")
    return json.loads(match.group(1))


def cell_val(c, idx):
    if idx >= len(c) or c[idx] is None:
        return ""
    v = c[idx].get("f") if c[idx].get("f") is not None else c[idx].get("v")
    return str(v).strip() if v is not None else ""


def fetch_fred_series(series_id, count=18):
    """從 St. Louis Fed FRED 官方公開 CSV 端點讀取最新時間序列"""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    command = ["curl", "--fail", "--silent", "--show-error", "--location",
               "--connect-timeout", "5", "--max-time", "12", "--retry", "1",
               "--proto", "=https", "--proto-redir", "=https", url]
    try:
        csv = subprocess.run(command, check=True, capture_output=True, text=True, timeout=28).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise OSError(f"FRED CSV request failed for {series_id}") from exc
    obs = []
    for line in csv.strip().splitlines()[-count:]:
        parts = line.split(",")
        if len(parts) != 2:
            continue
        day, raw = (part.strip() for part in parts)
        try:
            date.fromisoformat(day)
            value = float(raw)
        except ValueError:
            continue
        if math.isfinite(value):
            obs.append({"date": day, "period": day[:7], "value": value})
    return obs


EMPLOYMENT = {
    "nfp": ("PAYEMS", 10.0, "CES0000000001"),
    "adp": ("ADPMNUSNERSA", 10000.0, None),
    "unrate": ("UNRATE", None, "LNS14000000"),
}
NEW_YORK = ZoneInfo("America/New_York")


def prior_month(period, offset=1):
    year, month = map(int, period.split("-"))
    year, month = divmod(year * 12 + month - 1 - offset, 12)
    return f"{year:04d}-{month + 1:02d}"


def release_visible(indicator_id, release, now):
    hour, minute = (8, 15) if indicator_id == "adp" else (8, 30)
    scheduled = datetime.combine(date.fromisoformat(release), time(hour, minute), NEW_YORK)
    return now >= scheduled


def fetch_bls_series(series_id):
    url = f"https://api.bls.gov/publicAPI/v2/timeseries/data/{series_id}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.load(resp)
    if payload.get("status") != "REQUEST_SUCCEEDED":
        raise ValueError("BLS did not return a successful response")
    obs = []
    for row in payload["Results"]["series"][0]["data"]:
        period = row["period"]
        if not re.fullmatch(r"M(0[1-9]|1[0-2])", period):
            continue
        try:
            value = float(row["value"])
        except ValueError:
            continue
        if math.isfinite(value):
            obs.append({"period": f"{row['year']}-{period[1:]}", "value": value})
    return obs


def read_public_text(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=12) as response:
        return response.read().decode("utf-8", errors="replace")


def adp_release_observation(item, period, release):
    # Match the official monthly release date and month; never match a weekly update.
    list_url = "https://mediacenter.adp.com/press-releases?" + urllib.parse.urlencode(
        {"keywords": "ADP National Employment Report", "year": release[:4]})
    listing = read_public_text(list_url)
    prefix = f"https://mediacenter.adp.com/{release}-ADP-National-Employment-Report-"
    links = re.findall(r'href=["\'](' + re.escape(prefix) + r'[^"\'?#]+)', listing, re.I)
    month = calendar.month_name[int(period[5:])]
    prev_month = calendar.month_name[int(prior_month(period)[5:])]
    for url in dict.fromkeys(html.unescape(link) for link in links):
        report = read_public_text(url)
        title_match = re.search(r"<title>([^<]*)</title>", report, re.I)
        title = html.unescape(title_match[1]) if title_match else ""
        headline = re.search(
            rf"Private.Sector Employment (Increased|Decreased) by ([\d,]+) Jobs in {month}\b",
            title, re.I,
        )
        if not headline:
            continue
        magnitude = int(headline[2].replace(",", ""))
        current = round(magnitude * (1 if headline[1].lower() == "increased" else -1) / 10000, 1)
        clean = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", report)).split())
        revised = re.search(
            rf"The {prev_month} total number of jobs (added|lost) was revised from [\d,]+ to ([\d,]+)",
            clean, re.I,
        )
        previous = (f"{int(revised[2].replace(',', '')) * (1 if revised[1].lower() == 'added' else -1) / 10000:+.1f} 萬"
                    if revised else "—")
        expanding = current >= 5.0
        return dict(value=f"{current:+.1f} 萬人", numericValue=current,
                    prevValue=previous, metaLeft=f"前期: {previous} ｜ 預期: {item.get('consensus', '—')}",
                    referencePeriod=period, releaseDateISO=release, releaseDate=release[5:].replace("-", "/"),
                    sourceUrl=url, badgeText="穩健擴張" if expanding else "動能放緩",
                    badgeClass="status-solid" if expanding else "status-easing")
    return None


def employment_observation(item, observations, now):
    """Accept an observation only with adjacent months and its own release date."""
    ind_id = item["id"]
    _, divisor, _ = EMPLOYMENT[ind_id]
    values = {obs["period"]: obs["value"] for obs in observations}
    if not values:
        return None
    period = max(values)
    stored = item.get("referencePeriod", "")
    if period < stored:
        return None
    consecutive = [prior_month(period, offset) for offset in range(2 if divisor is None else 3)]
    if not all(month in values and math.isfinite(values[month]) for month in consecutive):
        return None
    matching_dates = [
        release for release in item["releaseSchedule"]
        if prior_month(release[:7]) == period
    ]
    release = item.get("releaseDateISO") if period == stored else None
    if not release:
        if len(matching_dates) != 1:
            return None
        release = matching_dates[0]
    if not release_visible(ind_id, release, now):
        return None
    latest, previous, *third = (values[month] for month in consecutive)
    if divisor is None:
        current, prev = round(latest, 1), round(previous, 1)
        if not 0 <= current <= 100 or not 0 <= prev <= 100:
            return None
        value, prev_value = f"{current:.1f}%", f"{prev:.1f}%"
        badge_text, badge_class = "失業率", "status-solid"
        benchmark = f"預期: {item.get('consensus', '—')}"
    else:
        current, prev = round((latest - previous) / divisor, 1), round((previous - third[0]) / divisor, 1)
        value, prev_value = f"{current:+.1f} 萬人", f"{prev:+.1f} 萬"
        expanding = current >= (10.0 if ind_id == "nfp" else 5.0)
        badge_text = "動能放緩" if not expanding else ("就業穩健" if ind_id == "nfp" else "穩健擴張")
        badge_class = "status-solid" if expanding else "status-easing"
        benchmark = (f"均值: {item.get('consensus', '—')}".replace("(均值)", "")
                     if ind_id == "nfp" else f"預期: {item.get('consensus', '—')}")
    if ind_id == "adp":
        prior_url = item.get("sourceUrl", "")
        source_url = (prior_url if prior_url.startswith(f"https://mediacenter.adp.com/{release}-")
                      else "https://adpemploymentreport.com/")
    else:
        year, month, day = release.split("-")
        source_url = f"https://www.bls.gov/news.release/archives/empsit_{month}{day}{year}.htm"
    return dict(value=value, numericValue=current, prevValue=prev_value,
                metaLeft=f"前期: {prev_value} ｜ {benchmark}", referencePeriod=period,
                releaseDateISO=release, releaseDate=release[5:].replace("-", "/"),
                sourceUrl=source_url, badgeText=badge_text, badgeClass=badge_class)


def sync_employment_indicator(item, now):
    ind_id = item["id"]
    series, _, bls_series = EMPLOYMENT[ind_id]
    before = dict(item)
    item["releaseSchedule"] = sorted(set(OFFICIAL_RELEASE_SCHEDULES[ind_id]) | set(item.get("releaseSchedule", [])))
    due = [d for d in item["releaseSchedule"] if release_visible(ind_id, d, now)]
    upcoming = [d for d in item["releaseSchedule"] if d not in due]
    latest_due = due[-1] if due else ""
    expected = prior_month(latest_due[:7]) if latest_due else ""
    try:
        candidate = employment_observation(item, fetch_fred_series(series, 8), now)
    except (OSError, ValueError) as exc:
        print(f"[WARN] {series}: {exc}")
        candidate = None
    if bls_series and expected and (not candidate or candidate["referencePeriod"] < expected):
        try:
            fallback = employment_observation(item, fetch_bls_series(bls_series), now)
            if fallback and (not candidate or fallback["referencePeriod"] >= candidate["referencePeriod"]):
                candidate = fallback
        except (OSError, ValueError, KeyError, IndexError) as exc:
            print(f"[WARN] BLS {bls_series}: {exc}")
    if ind_id == "adp" and expected and (not candidate or candidate["referencePeriod"] < expected):
        try:
            fallback = adp_release_observation(item, expected, latest_due)
            if fallback:
                candidate = fallback
        except (OSError, ValueError) as exc:
            print(f"[WARN] ADP release: {exc}")
    if candidate:
        item.update(candidate)
    if expected > item.get("referencePeriod", ""):
        item["pendingReleaseDate"] = latest_due
        item["pendingReferencePeriod"] = expected
        print(f"::warning::{ind_id}: still awaiting {expected}; retaining last confirmed observation")
    else:
        item.pop("pendingReleaseDate", None)
        item.pop("pendingReferencePeriod", None)
    item["nextReleaseDate"] = upcoming[0] if upcoming else ""
    return before != item


INFLATION_SERIES = {"core_pce": ("PCEPILFE",), "headline_pce": ("PCEPI",),
                    "ppi": ("PPIFIS", "PPIFES")}

def inflation_release(ind_id, period, read=read_public_text):
    """Require an official release whose headline and date identify this observation."""
    year, month = map(int, period.split("-"))
    name = calendar.month_name[month]
    if ind_id == "ppi":
        url = "https://www.bls.gov/news.release/ppi.nr0.htm"
        headline = rf"PRODUCER PRICE INDEXES\s*[-–—]\s*{name}\s+{year}"
        stamp = r"embargoed until.{0,130}?8:30\s+a\.m\.\s*\(ET\)"
    else:
        slug = f"personal-income-and-outlays-{name.lower()}-{year}"
        headline = rf"Personal Income and Outlays,\s*{name}\s+{year}"
        stamp = r"EMBARGOED UNTIL RELEASE AT\s+8:30\s+a\.m\.\s+E[DS]T"
    urls = [url] if ind_id == "ppi" else [
        f"https://www.bea.gov/news/{y}/{slug}" for y in (year, year + 1)
    ]
    for url in urls:
        try:
            doc = html.unescape(re.sub(r"<[^>]+>", " ", read(url)))
        except (OSError, ValueError):
            continue
        doc = " ".join(doc.split())
        if not re.search(headline, doc, re.I):
            continue
        match = re.search(stamp + r"[\s,]+\w+,\s+(\w+\s+\d{1,2},\s+\d{4})", doc, re.I)
        if not match:
            continue
        try:
            issued = datetime.strptime(match[1], "%B %d, %Y").date()
        except ValueError:
            continue
        if not date(year, month, 1) < issued <= date.fromisoformat(period + "-01") + timedelta(days=100):
            continue
        if ind_id == "ppi":
            url = f"https://www.bls.gov/news.release/archives/ppi_{issued:%m%d%Y}.htm"
        return issued.isoformat(), url
    return None

def inflation_observation(item, series, now, resolver=inflation_release):
    ind_id = item["id"]
    by_period = [{x["period"]: x["value"] for x in obs} for obs in series]
    if not all(by_period):
        return None
    newest = {max(values) for values in by_period}
    if len(newest) != 1:
        return None
    period = newest.pop()
    stored = item.get("referencePeriod", "")
    if period < stored:
        return None
    needed = [period, prior_month(period, 12), prior_month(period), prior_month(period, 13)]
    if not all(all(k in values and math.isfinite(values[k]) and values[k] > 0 for k in needed) for values in by_period):
        return None
    if period == stored and item.get("releaseDateISO"):
        published = (item["releaseDateISO"], item["sourceUrl"])
    else:
        published = resolver(ind_id, period)
    if not published or not release_visible(ind_id, published[0], now):
        return None
    release, url = published
    current, prior = [
        round((by_period[0][needed[i]] / by_period[0][needed[i + 1]] - 1) * 100, 1) for i in (0, 2)
    ]
    movement = "年增率趨緩" if current < prior else ("年增率走高" if current > prior else "年增率持平")
    consensus = item.get("consensus") if period == stored else None
    out = dict(referencePeriod=period, releaseDateISO=release, releaseDate=release[5:].replace("-", "/"),
               sourceUrl=url, value=f"{current:.1f}%", numericValue=current, prevValue=f"{prior:.1f}%",
               metaLeft=f"前期: {prior:.1f}%" + (f" ｜ 預期: {consensus}" if consensus else ""),
               badgeText=movement, badgeClass="status-easing" if current < prior else "status-sticky")
    if ind_id == "ppi":
        core = round((by_period[1][needed[0]] / by_period[1][needed[1]] - 1) * 100, 1)
        out.update(value=f"{current:.1f}% / {core:.1f}%", coreNumericValue=core,
                   metaLeft=f"整體前期: {prior:.1f}% ｜ 核心不含食品及能源")
    return out

def sync_inflation_indicator(item, now, observations, resolver=inflation_release):
    before = dict(item)
    key = item["id"]
    schedule = sorted(set(OFFICIAL_RELEASE_SCHEDULES[key]) | set(item.get("releaseSchedule", [])))
    due = [d for d in schedule if release_visible(key, d, now)]
    item["releaseSchedule"] = schedule
    candidate = inflation_observation(item, observations, now, resolver)
    if candidate:
        if candidate["referencePeriod"] != item.get("referencePeriod"):
            item.pop("consensus", None)
        item.update(candidate)
    # A future scheduled release is advisory. It is never used as the actual release date.
    expected = prior_month(due[-1][:7]) if due else ""
    if expected > item.get("referencePeriod", ""):
        item.update(pendingReferencePeriod=expected, pendingReleaseDate=due[-1])
        print(f"::warning::{key}: awaiting verified observation for {expected}")
    else:
        item.pop("pendingReferencePeriod", None)
        item.pop("pendingReleaseDate", None)
    item["nextReleaseDate"] = next((d for d in schedule if d not in due), "")
    return item != before

def sync_macro_indicators(now_tpe, employment_only=False):
    if not os.path.exists(MACRO_JSON_PATH):
        raise FileNotFoundError(MACRO_JSON_PATH)
    with open(MACRO_JSON_PATH, "r", encoding="utf-8") as f:
        macro_data = json.load(f)
    indicators = {item["id"]: item for item in macro_data.get("indicators", [])}
    updated = False
    for ind_id in EMPLOYMENT:
        if ind_id in indicators:
            updated = sync_employment_indicator(indicators[ind_id], now_tpe) or updated
    if not employment_only:
        from functools import lru_cache
        read = lru_cache(maxsize=5)(read_public_text)
        release = lambda key, period: inflation_release(key, period, read)
        for ind_id, series in INFLATION_SERIES.items():
            if ind_id not in indicators:
                continue
            try:
                obs = [fetch_fred_series(symbol, 20) for symbol in series]
            except (OSError, ValueError) as exc:
                print(f"::warning::{ind_id}: {exc}; retaining last verified observation")
                obs = [[] for _ in series]
            updated = sync_inflation_indicator(indicators[ind_id], now_tpe, obs, release) or updated

    if updated:
        macro_data["updatedAt"] = now_tpe.isoformat(timespec="seconds")
        temp_path = MACRO_JSON_PATH + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(macro_data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(temp_path, MACRO_JSON_PATH)

    # 同步寫入 index.html 與 nasdaq/index.html 的靜態預設 DOM
    for rel_html in ("index.html", os.path.join("nasdaq", "index.html")):
        html_path = os.path.join(BASE_DIR, rel_html)
        if not os.path.exists(html_path):
            continue
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
        orig_html = html
        for ind_id, item in indicators.items():
            html = re.sub(
                rf'(<div class="ind-value mono" id="ind-val-{re.escape(ind_id)}">)([^<]*)(</div>)',
                rf'\g<1>{item["value"]}\g<3>',
                html,
            )
            html = re.sub(
                rf'(<span class="tag-status [^"]*" id="ind-badge-{re.escape(ind_id)}">)([^<]*)(</span>)',
                rf'<span class="tag-status {item.get("badgeClass", "status-solid")}" id="ind-badge-{ind_id}">{item.get("badgeText", "")}</span>',
                html,
            )
            html = re.sub(
                rf'(<span id="ind-meta-left-{re.escape(ind_id)}">)([^<]*)(</span>)',
                rf'\g<1>{item["metaLeft"]}\g<3>',
                html,
            )
            next_rel = item.get("nextReleaseDate", "")
            next_short = f"{next_rel[5:7]}/{next_rel[8:10]}" if len(next_rel) >= 10 else ""
            right_label = f"發布: {item['releaseDate']}"
            if item.get("referencePeriod"):
                right_label = f"{item['referencePeriod']} · {right_label}"
            if item.get("pendingReferencePeriod"):
                right_label += f" · {item['pendingReferencePeriod']} 待更新"
            if next_short:
                right_label += f" · 下期 {next_short}"
            html = re.sub(
                rf'(<span id="ind-meta-right-{re.escape(ind_id)}">)([\s\S]*?)(</span>)',
                rf'\g<1>{right_label}\g<3>',
                html,
            )
        if "core_pce" in indicators:
            html = re.sub(
                r'(<span id="header-core-pce-val">)([^<]*)(</span>)',
                rf'\g<1>{indicators["core_pce"]["value"]}\g<3>',
                html,
            )
        if html != orig_html:
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html)

    print("Successfully synced macro_indicators.json and static HTML snapshots.")
    return updated


def main():
    tz_tpe = timezone(timedelta(hours=8))
    now_tpe = datetime.now(tz_tpe)
    with open(EARNINGS_JSON_PATH, "r", encoding="utf-8") as f:
        hub = json.load(f)

    try:
        main_data = fetch_gviz_json(MAIN_SHEET_ID)
        rows = main_data.get("table", {}).get("rows", [])
        for r in rows:
            c = r.get("c") or []
            k = cell_val(c, 0)
            v = cell_val(c, 1)
            if "Baseline Date" in k and v:
                hub["baselineDate"] = v
            elif "Treasury Yield" in k and v:
                m = re.search(r"([0-9]+\.[0-9]+)", v)
                if m:
                    hub["us10yYield"] = float(m.group(1))
            elif "FOMC" in k and v:
                m = re.search(r"(\d{4}-\d{2}-\d{2})", v)
                if m:
                    hub["fomcNextMeeting"] = m.group(1)

            # A6:O36 標的列
            sym = cell_val(c, 1)
            if re.match(r"^[A-Z.]{1,6}$", sym) and sym != "代號":
                next_ed = cell_val(c, 5)
                diag_raw = cell_val(c, 14)
                m_ed = re.search(r"(\d{4}-\d{2}-\d{2})", next_ed)
                if m_ed:
                    hub.setdefault("earningsDates", {})[sym] = m_ed.group(1)
                if diag_raw and "|" in diag_raw:
                    parts = [p.strip() for p in diag_raw.split("|", 1)]
                    summary_txt, url_txt = parts[0], parts[1]
                    for d in hub.get("recentDiagnostics", []):
                        if d.get("symbol") == sym:
                            d["actualSummary"] = summary_txt
                            if url_txt.startswith("http"):
                                d["sourceUrl"] = url_txt
    except Exception as e:
        print(f"Warning syncing Main Sheet: {e}")

    hub["updatedAt"] = now_tpe.isoformat(timespec="seconds")
    with open(EARNINGS_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(hub, f, ensure_ascii=False, indent=2)
    print("Successfully synced earnings_hub.json from Google Sheets.")

    # 同步六大核心總經指標與排程日期推進
    sync_macro_indicators(now_tpe)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--employment-only", action="store_true")
    parser.add_argument("--macro-only", action="store_true")
    args = parser.parse_args()
    if args.macro_only:
        sync_macro_indicators(datetime.now(timezone(timedelta(hours=8))))
    elif args.employment_only:
        sync_macro_indicators(datetime.now(timezone(timedelta(hours=8))), employment_only=True)
    else:
        main()
