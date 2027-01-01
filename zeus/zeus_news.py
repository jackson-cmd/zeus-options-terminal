"""Free news wire for the Digest: Finviz + WSJ + MarketWatch, bilingual.

  WSJ          public Dow Jones RSS (Markets, Business, Tech, World)
  MarketWatch  public Dow Jones RSS (Top stories, Bulletins)
  Finviz       finviz.com/news (free page, polite single request) or, with a
               Finviz Elite token, the official news export

Headlines and teasers are translated to Chinese with the same translation chain
the Benzinga digest uses, then merged into the Digest's bilingual store, so the
"Today" and "Calendar" views, source chips, read/unread, likes and AI summaries
all work for these sources exactly as they do for Benzinga.

Full articles open on the publisher's site in your browser (your own
subscription, if you have one). Nothing is republished.
"""
from __future__ import annotations

import csv
import io
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import parse_qs, quote, urlsplit

import zeus_config as hc

try:
    from zoneinfo import ZoneInfo
    _ET = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover
    _ET = timezone(timedelta(hours=-5))

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")

WSJ_FEEDS = {
    "Markets": "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain",
    "Business": "https://feeds.content.dowjones.io/public/rss/WSJcomUSBusiness",
    "Tech": "https://feeds.content.dowjones.io/public/rss/RSSWSJD",
    "World": "https://feeds.content.dowjones.io/public/rss/RSSWorldNews",
}
MW_FEEDS = {
    "Top Stories": "https://feeds.content.dowjones.io/public/rss/mw_topstories",
    "Bulletins": "https://feeds.content.dowjones.io/public/rss/mw_bulletins",
}
FINVIZ_FREE = "https://finviz.com/news.ashx"
FINVIZ_ELITE = "https://elite.finviz.com/news_export.ashx?v=1&auth={token}"
KEEP_DAYS = 30
_last_status: dict = {}
_health: dict = {}          # source -> {"ok": ms of the last good fetch, "error": why the last one failed, or ""}
TRANSLATE_TRIES = 8         # a headline that came back untranslated is asked for again, after 5, 10, 20... minutes
TRANSLATE_RETRY_MAX = 60    # at most this many old headlines per round


def _get(url: str, timeout: int = 20) -> str:
    import requests
    r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}, timeout=timeout)
    r.raise_for_status()
    return r.text


def _clean(s: str | None) -> str:
    s = unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def _ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def _drop_tracking(link: str) -> str:
    """WSJ and MarketWatch links carry tracking parameters: drop the query string for those
    hosts only, judged by the host name rather than by text anywhere in the URL.
    A MarketWatch bulletin is /bulletins/redirect/go?g=ID: the ID is the story. Without it every
    bulletin had the same address, so only the first one was kept and its link led nowhere."""
    parts = urlsplit(link)
    host = (parts.hostname or "").lower()
    if host in ("wsj.com", "marketwatch.com") or host.endswith((".wsj.com", ".marketwatch.com")):
        story = parse_qs(parts.query).get("g") if "/redirect/" in parts.path else None
        return link.split("?")[0] + (f"?g={quote(story[0])}" if story else "")
    return link


def _rss(url: str, source: str, section: str) -> list[dict]:
    xml = _get(url)
    root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    out = []
    for it in root.iter("item"):
        title = _clean(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        if not title or not link:
            continue
        pub = it.findtext("pubDate") or ""
        try:
            dt = parsedate_to_datetime(pub)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            dt = datetime.now(timezone.utc)
        out.append({"url": _drop_tracking(link),
                    "title": title, "teaser": _clean(it.findtext("description"))[:500],
                    "source": source, "section": section, "ts": _ms(dt),
                    "date": dt.astimezone(_ET).strftime("%Y-%m-%d")})
    return out


def _feeds(source: str, feeds: dict) -> list[dict]:
    """All sections of one publisher. One broken section is noted; when none answers the fetch has
    failed, and must not pass for a publisher without news."""
    out, errors = [], []
    for sec, url in feeds.items():
        try:
            out += _rss(url, source, sec)
            _last_status.pop(f"{source}:{sec}", None)
        except Exception as e:
            errors.append(e)
            _last_status[f"{source}:{sec}"] = f"error: {e}"
    if errors and len(errors) == len(feeds):
        raise errors[0]
    return out


def fetch_wsj() -> list[dict]:
    return _feeds("WSJ", WSJ_FEEDS)


def fetch_marketwatch() -> list[dict]:
    return _feeds("MarketWatch", MW_FEEDS)


_FV_ROW = re.compile(r'<tr[^>]*news_table-row[^>]*>(.*?)</tr>', re.S)
_FV_DATE = re.compile(r'news_date-cell[^>]*>\s*([^<]+?)\s*<')
_FV_LINK = re.compile(r'<a href="([^"]+)"[^>]*class="nn-tab-link"[^>]*>(.*?)</a>', re.S)
_FV_SRC = re.compile(r'icons_news[^#"]*#([a-z0-9\-]+?)-(?:light|dark)')


def _finviz_time(txt: str, now_et: datetime) -> datetime:
    txt = txt.strip()
    m = re.match(r"^(\d{1,2}):(\d{2})(AM|PM)$", txt, re.I)
    if m:
        h, mi, ap = int(m.group(1)), int(m.group(2)), m.group(3).upper()
        h = (h % 12) + (12 if ap == "PM" else 0)
        dt = now_et.replace(hour=h, minute=mi, second=0, microsecond=0)
        if dt > now_et + timedelta(minutes=5):
            dt -= timedelta(days=1)
        return dt
    m = re.match(r"^([A-Za-z]{3})-(\d{1,2})(?:-(\d{2,4}))?$", txt)
    if m:
        mon = datetime.strptime(m.group(1), "%b").month
        year = now_et.year
        dt = now_et.replace(month=mon, day=int(m.group(2)), hour=12, minute=0, second=0, microsecond=0)
        if dt > now_et + timedelta(days=1):
            dt = dt.replace(year=year - 1)
        return dt
    return now_et


def fetch_finviz() -> list[dict]:
    token = (hc.get("finviz_elite_token") or "").strip()
    now_et = datetime.now(_ET)
    if token:
        text = _get(FINVIZ_ELITE.format(token=token))
        out = []
        for row in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
            r = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            title, url = r.get("title"), r.get("url") or r.get("link")
            if not title or not url:
                continue
            try:
                dt = datetime.strptime(r.get("date", ""), "%Y-%m-%d %H:%M:%S").replace(tzinfo=_ET)
            except Exception:
                dt = now_et
            out.append({"url": url, "title": title, "teaser": "", "source": "Finviz",
                        "section": r.get("source") or r.get("category") or "Finviz Elite",
                        "ts": _ms(dt), "date": dt.strftime("%Y-%m-%d")})
        return out
    html = _get(FINVIZ_FREE)
    out = []
    for row in _FV_ROW.findall(html):
        lm = _FV_LINK.search(row)
        if not lm:
            continue
        url, title = lm.group(1).strip(), _clean(lm.group(2))
        if not url.startswith("http"):
            url = "https://finviz.com" + url
        dm = _FV_DATE.search(row)
        dt = _finviz_time(dm.group(1), now_et) if dm else now_et
        sm = _FV_SRC.search(row)
        pub = (sm.group(1).replace("-", " ").title() if sm else "")
        art = {"url": url, "title": title, "teaser": "", "source": "Finviz", "section": pub or "Finviz",
               "ts": _ms(dt), "date": dt.strftime("%Y-%m-%d")}
        if not dm or ":" not in dm.group(1):
            art["dayOnly"] = True      # Finviz gave a day, no time: ts is noon, only for sorting
        out.append(art)
    return out


FETCHERS = {"finviz": fetch_finviz, "wsj": fetch_wsj, "marketwatch": fetch_marketwatch}


def enabled_sources() -> list[str]:
    raw = str(hc.get("free_news_sources") or "")
    return [s.strip().lower() for s in raw.split(",") if s.strip().lower() in FETCHERS]


def _translate(texts: list[str]) -> list[str]:
    mode = str(hc.get("news_translate") or "auto").lower()
    if mode == "off" or not texts:
        return [""] * len(texts)
    if mode == "ai":                   # with a news AI set, translate_lines() below asks it first
        try:
            import zeus_ai
            if zeus_ai.available() and not zeus_ai.news_ready():
                joined = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(texts))
                out, _, err = zeus_ai.complete(
                    "Translate each numbered English financial headline into concise Simplified Chinese. "
                    "Answer with the same numbering, one per line, nothing else.", joined, model="haiku")
                if out and not err:
                    lines = {}
                    for ln in out.splitlines():
                        m = re.match(r"^\s*(\d+)[.)、]\s*(.+)$", ln)
                        if m:
                            lines[int(m.group(1))] = m.group(2).strip()
                    if len(lines) >= len(texts) * 0.8:
                        return [lines.get(i + 1, "") for i in range(len(texts))]
        except Exception:
            pass
    try:
        from benzinga_mcp.digest import translate_lines
        res = translate_lines(texts)
        return [(z if z and z != t else "") for z, t in zip(res, texts)]
    except Exception:
        return [""] * len(texts)


def _retry_titles(articles: list[dict]) -> None:
    """Translation runs once, when a story arrives. While the translator was down that left headlines
    without Chinese for good, so they are asked for again, newest first, with longer and longer waits."""
    if str(hc.get("news_translate") or "google").lower() == "off":
        return
    now = int(time.time() * 1000)
    todo = [a for a in articles if a.get("title") and not a.get("titleZh")
            and int(a.get("zhTries") or 0) < TRANSLATE_TRIES and int(a.get("zhNext") or 0) <= now]
    todo = sorted(todo, key=lambda a: -int(a.get("ts") or 0))[:TRANSLATE_RETRY_MAX]
    if not todo:
        return
    for a, z in zip(todo, _translate([a["title"] for a in todo])):
        a["titleZh"] = z
        if z:
            a.pop("zhTries", None)
            a.pop("zhNext", None)
        else:
            a["zhTries"] = int(a.get("zhTries") or 0) + 1
            a["zhNext"] = now + 300_000 * 2 ** (a["zhTries"] - 1)


def _take_changes(old: dict, new: dict) -> None:
    """A story that is already stored came in again: the publisher may have rewritten the headline."""
    if old.get("source") != new.get("source"):
        return
    if new.get("dayOnly") and old.get("ts") == new.get("ts"):
        old["dayOnly"] = True          # stored before this mark existed
    if new.get("title") and new["title"] != old.get("title"):
        old.update(title=new["title"], titleZh="", zhTries=0, zhNext=0)


def refresh(state: dict) -> tuple[dict, dict]:
    """Fetch enabled sources and merge into the bilingual `state` (same schema
    the Digest reads from /api/bilingual/data). Returns (new_state, report)."""
    report = {}
    have = {a.get("url"): a for a in (state.get("articles") or []) if isinstance(a, dict) and a.get("url")}
    fresh: list[dict] = []
    for src in enabled_sources():
        try:
            items = FETCHERS[src]()
            report[src] = len(items)
            _last_status[src] = f"ok {len(items)} @ {datetime.now().strftime('%H:%M')}"
            _health[src] = {"ok": int(time.time() * 1000), "error": ""}
            fresh += items
        except Exception as e:
            report[src] = f"error: {e}"
            _last_status[src] = f"error: {e}"
            _health[src] = {"ok": (_health.get(src) or {}).get("ok", 0), "error": str(e)[:200] or type(e).__name__}
    new = [a for a in fresh if a["url"] not in have]
    known = {}
    for a in fresh:                    # one story can be in several sections; the first one counts
        if a["url"] in have:
            known.setdefault(a["url"], a)
    for url, a in known.items():
        _take_changes(have[url], a)
    # dedupe by url within this batch
    seen_urls, uniq = set(), []
    for a in new:
        if a["url"] in seen_urls:
            continue
        seen_urls.add(a["url"])
        uniq.append(a)
    if uniq:
        zh_titles = _translate([a["title"] for a in uniq])
        teasers = [a for a in uniq if a.get("teaser")]
        zh_teasers = _translate([a["teaser"] for a in teasers]) if teasers else []
        for a, z in zip(uniq, zh_titles):
            a["titleZh"] = z
        for a, z in zip(teasers, zh_teasers):
            a["teaserZh"] = z
    for a in uniq:
        have[a["url"]] = a
    _retry_titles([a for u, a in have.items() if u not in seen_urls])
    cutoff = _ms(datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS))
    arts = sorted((a for a in have.values() if int(a.get("ts") or 0) >= cutoff),
                  key=lambda a: -int(a.get("ts") or 0))
    keep = {a["url"] for a in arts}
    out = dict(state)
    out["articles"] = arts
    out["sections"] = sorted({a.get("source", "") for a in arts if a.get("source")})
    for k in ("seen", "saved", "deleted"):
        m = dict(out.get(k) or {})
        out[k] = {u: v for u, v in m.items() if u in keep or k == "saved"}
    out["updatedAt"] = int(time.time() * 1000)
    report["new"] = len(uniq)
    report["total"] = len(arts)
    return out, report


def status() -> dict:
    return {"sources": enabled_sources(), "last": dict(_last_status), "health": {k: dict(v) for k, v in _health.items()},
            "finviz_mode": "elite" if hc.get("finviz_elite_token") else "free"}
