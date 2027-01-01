"""Trade Journal — Auto-generated decision entries for real TastyTrade trades.

Two append-only JSONL files in trade_journal/data/:
  entries_open.jsonl   — one row per opened trade (pending until user fills)
  entries_close.jsonl  — one row per closed trade (pending until user fills)
A separate JSON file tracks user-added custom chip options:
  entries_options.json — {section_name: [user-added chip values]}

Source of trades: trade_journal/trades_raw.json (refreshed hourly by
fetch_trades.py). We group transactions into "trades" by symbol, then
match opens with closes FIFO. For each trade we ensure exactly one Open
Entry exists, and (if closed) exactly one Close Entry.
"""
from __future__ import annotations

import datetime
import functools
import itertools
import json
import math
import os
import re
import threading
import uuid
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

import trade_economics as _te

_THIS_DIR = Path(__file__).resolve().parent
DATA_DIR = _THIS_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

OPEN_PATH = DATA_DIR / "entries_open.jsonl"
CLOSE_PATH = DATA_DIR / "entries_close.jsonl"
OPTIONS_PATH = DATA_DIR / "entries_options.json"
TRADES_RAW_PATH = DATA_DIR / "trades_raw.json"   # inside the runtime data folder (outside the code)
MERGES_PATH = DATA_DIR / "entry_merges.json"   # 作者把同票同天的多单合并成一单(可逆)
PARKED_PATH = DATA_DIR / "entries_parked.jsonl"   # what was written about a trade that is not there now
SCREENSHOTS_DIR = DATA_DIR / "screenshots"

# Held while a file is read, changed and written back. The server answers requests in several threads,
# and a picture saved during a sync used to undo it, or to be undone by it.
_save_lock = threading.RLock()
# One sync at a time: two at once gave the same new trade two ids, and the page kept the lost one.
_sync_lock = threading.Lock()

_NY = ZoneInfo("America/New_York")


def trading_day(ts: str) -> str:
    """The New York date of a broker timestamp, which is in UTC: 20:30 in New York is already the next
    day there. A plain date stays as it is."""
    if not ts or len(ts) <= 10:
        return ts or ""
    try:
        at = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return ts[:10]
    if at.tzinfo is None:
        at = at.replace(tzinfo=datetime.timezone.utc)
    return at.astimezone(_NY).date().isoformat()


# ── Default chip options (visible by default; user can add more) ───────────

DEFAULT_OPTIONS: dict[str, list[str]] = {
    # Open Entry sections
    "logic_type": [
        "Momentum", "Mean Reversion", "Dip Buy", "Earnings Play",
        "Hedge", "IV Crush", "Theta Decay",
    ],
    "signal_sources": [
        "Winrate", "Barchart", "Benzinga", "OptionStrat",
        "Technical Analysis", "Fundamental", "News", "Chart Pattern",
    ],
    "confidence": [
        "Gambling", "Low", "Medium", "High", "System Signal",
    ],
    "checklist": [
        "Followed system rules",
        "Risk ≤2% of account",
        "R:R ≥1.5",
        "Stop level defined",
        "No earnings in expiry window",
        "Under daily loss limit",
        "Not a revenge trade (after big loss)",
        "Not a FOMO trade (after big win)",
    ],
    "emotion_keys": [
        "excitement", "anxiety", "fomo", "revenge",
        "panic", "extreme_confidence",      # added by user
        "slept_7h", "stable_today",
    ],
    # Close Entry sections
    "close_logic": [
        "Stop loss hit",
        "Take profit hit",
        "Held to expiration",
        "Reduced risk (close part)",
        "Time stop (DTE)",
        "News-driven exit",
    ],
    "mistakes_made": [
        "Chased price",
        "Sized too big",
        "No clear stop",
        "Against trend",
        "Earnings within window",
        "Overconfidence",
        "Doubled down after a loss",      # 亏损后以小博大
        "Followed someone else's idea",   # 听从别人的订单
        "Skipped research",               # 没有做好research
        "Too many open positions",        # 开仓太多
        "Risk too concentrated",          # 风险太集中
        "Moved stop after entry",
        "Closed early on noise",
        "Held losers too long",
    ],
    "rule_changes_midway": [
        "Moved stop further",
        "Added size",
        "Closed early (winner)",
        "Closed early (panic)",
        "Extended target",
        "Nothing — followed plan",
    ],
}


# ── Persistence helpers ───────────────────────────────────────────────────

def _locked(fn):
    @functools.wraps(fn)
    def run(*a, **k):
        with _save_lock:
            return fn(*a, **k)
    return run


def _append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _save_lock:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")


def _read_jsonl(path: Path) -> tuple[list[dict], list[str]]:
    """The records, and the lines that are none (cut off, or edited by hand)."""
    if not path.exists():
        return [], []
    rows, damaged = [], []
    # surrogateescape: a damaged line goes back into the file byte for byte, valid UTF-8 or not
    for line in path.read_text(encoding="utf-8", errors="surrogateescape").split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            row = None
        if isinstance(row, dict):
            rows.append(row)
        else:
            damaged.append(line)
    return rows, damaged


def _load_jsonl(path: Path) -> list[dict]:
    return _read_jsonl(path)[0]


def damaged_lines() -> int:
    return sum(len(_read_jsonl(p)[1]) for p in (OPEN_PATH, CLOSE_PATH))


def _rewrite_jsonl(path: Path, rows: list[dict]) -> None:
    # Written beside the file and then put in its place: a crash or a full disk half way through
    # leaves the old records, not half of the new ones. A line that cannot be read comes along as it
    # is: what you wrote may still be in it.
    with _save_lock:
        damaged = _read_jsonl(path)[1]
        tmp = path.with_name(path.name + ".new")
        with tmp.open("w", encoding="utf-8", errors="surrogateescape", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, default=str) + "\n")
            for line in damaged:
                f.write(line + "\n")
        os.replace(tmp, path)


def load_open_entries() -> list[dict]:
    return _load_jsonl(OPEN_PATH)


def load_close_entries() -> list[dict]:
    return _load_jsonl(CLOSE_PATH)


@_locked
def upsert_open_entry(entry: dict) -> None:
    """Append if no entry has the same trade_id; else replace in place."""
    rows = load_open_entries()
    found = False
    for i, r in enumerate(rows):
        if r.get("trade_id") == entry.get("trade_id"):
            rows[i] = entry
            found = True
            break
    if not found:
        rows.append(entry)
    _rewrite_jsonl(OPEN_PATH, rows)


@_locked
def upsert_close_entry(entry: dict) -> None:
    rows = load_close_entries()
    found = False
    for i, r in enumerate(rows):
        if r.get("trade_id") == entry.get("trade_id"):
            rows[i] = entry
            found = True
            break
    if not found:
        rows.append(entry)
    _rewrite_jsonl(CLOSE_PATH, rows)


@_locked
def update_entry_fields(entry_id: str, updates: dict) -> bool:
    """Patch fields on an entry by id (open or close). Returns True if the entry exists.

    Only what the form and the Greeks code fill in can be changed. The rest (P/L, dates, legs, ids)
    comes from the fills and would be replaced by the next sync anyway."""
    for path, loader, allowed in ((OPEN_PATH, load_open_entries, _OPEN_USER_FIELDS),
                                  (CLOSE_PATH, load_close_entries, _CLOSE_USER_FIELDS)):
        rows = loader()
        for r in rows:
            if r.get("id") == entry_id:
                new = {k: v for k, v in updates.items() if k in allowed and k not in ("updated_at", "screenshots")}
                if new.get("status") not in (None, "pending", "completed"):
                    new.pop("status")
                r.update(new)
                r["updated_at"] = datetime.datetime.now().isoformat()
                _rewrite_jsonl(path, rows)
                return True
    return False


# ── User-added option management ──────────────────────────────────────────

def _read_json(path: Path, kind: type):
    """What the file holds, or None when it is not there, cut off or something else."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, kind) else None


def _write_json(path: Path, data: Any) -> None:
    """In one step. A file that could not be read is moved aside first: your own choices may still be in it."""
    with _save_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and _read_json(path, type(data)) is None:
            os.replace(path, path.with_name(f"{path.name}.damaged-{datetime.datetime.now():%Y%m%dT%H%M%S}"))
        tmp = path.with_name(path.name + ".new")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)


def _load_user_options() -> dict[str, list[str]]:
    return {k: v for k, v in (_read_json(OPTIONS_PATH, dict) or {}).items() if isinstance(v, list)}


def _save_user_options(opts: dict[str, list[str]]) -> None:
    _write_json(OPTIONS_PATH, opts)


def get_all_options() -> dict[str, dict]:
    """Return {section: {defaults: [...], custom: [...]}} for the UI.
    Defaults are immutable; custom entries are user-added and × removable.
    """
    user = _load_user_options()
    out = {}
    for section, defaults in DEFAULT_OPTIONS.items():
        out[section] = {
            "defaults": list(defaults),
            "custom": list(user.get(section, [])),
        }
    return out


@_locked
def add_custom_option(section: str, value: str) -> bool:
    """Add a user-defined chip to a section. No-op if already present (default
    or custom). Returns True if newly added."""
    value = (value or "").strip()
    if not value or section not in DEFAULT_OPTIONS:
        return False
    if value in DEFAULT_OPTIONS[section]:
        return False
    user = _load_user_options()
    custom = user.setdefault(section, [])
    if value in custom:
        return False
    custom.append(value)
    _save_user_options(user)
    return True


@_locked
def add_screenshot(entry_id: str, blob_bytes: bytes,
                    caption: str = "") -> Optional[dict]:
    """Save a screenshot blob for an entry, append metadata to the entry's
    `screenshots` list. Returns the screenshot record dict, or None if the
    entry doesn't exist."""
    if not blob_bytes:
        return None
    # Find which file (open or close) the entry lives in
    for path, loader in ((OPEN_PATH, load_open_entries),
                         (CLOSE_PATH, load_close_entries)):
        rows = loader()
        for i, r in enumerate(rows):
            if r.get("id") == entry_id:
                # Persist file under data/screenshots/<entry_id>/<ts>.png
                d = SCREENSHOTS_DIR / entry_id
                d.mkdir(parents=True, exist_ok=True)
                ts = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
                # add a short hex tag so multi-clicks-same-second don't collide
                tag = uuid.uuid4().hex[:6]
                fname = f"{ts}_{tag}.png"
                (d / fname).write_bytes(blob_bytes)
                rec = {
                    "filename": fname,
                    "caption": caption or "",
                    "added_at": datetime.datetime.now().isoformat(),
                    "size": len(blob_bytes),
                }
                rows[i].setdefault("screenshots", []).append(rec)
                rows[i]["updated_at"] = datetime.datetime.now().isoformat()
                _rewrite_jsonl(path, rows)
                return rec
    return None


@_locked
def remove_screenshot(entry_id: str, filename: str) -> bool:
    """Delete a screenshot file and remove its record from the entry. The file goes first: one that stays on
    the disk without its record would come back with the next sync (restore_screenshots). Raises OSError
    when it cannot be deleted."""
    # safety: keep filenames within the entry's dir
    if "/" in filename or "\\" in filename or filename.startswith("."):
        return False
    for path, loader in ((OPEN_PATH, load_open_entries),
                         (CLOSE_PATH, load_close_entries)):
        rows = loader()
        for i, r in enumerate(rows):
            if r.get("id") == entry_id:
                shots = r.get("screenshots") or []
                new_shots = [s for s in shots if s.get("filename") != filename]
                if len(new_shots) == len(shots):
                    return False
                (SCREENSHOTS_DIR / entry_id / filename).unlink(missing_ok=True)
                rows[i]["screenshots"] = new_shots
                rows[i]["updated_at"] = datetime.datetime.now().isoformat()
                _rewrite_jsonl(path, rows)
                return True
    return False


_SHOT_NAME = re.compile(r"(\d{8}T\d{6})_[0-9a-f]{6}\.png")      # as add_screenshot names them


@_locked
def restore_screenshots() -> int:
    """Pictures on the disk that their record does not list go back into its list. Returns how many.

    A sync used to rebuild every record without its list of screenshots, while the files stayed. Each
    folder has the id of its record, and only add_screenshot writes there, so nothing is guessed: a
    folder without a record, or a file with another name, is left alone. The caption is lost."""
    try:
        folders = {d.name: d for d in SCREENSHOTS_DIR.iterdir() if d.is_dir()}
    except OSError:
        return 0
    found = 0
    for path in (OPEN_PATH, CLOSE_PATH, PARKED_PATH) if folders else ():
        rows, before = _load_jsonl(path), found
        for r in rows:
            folder = folders.get(str(r.get("id")))
            if not folder:
                continue
            shots = r.get("screenshots") or []
            listed = {s.get("filename") for s in shots}
            lost = []
            for f in folder.iterdir():
                name = _SHOT_NAME.fullmatch(f.name)
                if name and f.name not in listed and f.stat().st_size:
                    try:
                        at = datetime.datetime.strptime(name.group(1), "%Y%m%dT%H%M%S").isoformat()
                    except ValueError:
                        continue
                    lost.append({"filename": f.name, "caption": "", "added_at": at, "size": f.stat().st_size})
            if lost:
                r["screenshots"] = sorted(shots + lost, key=lambda s: s.get("added_at") or "")
                found += len(lost)
        if found > before:
            _rewrite_jsonl(path, rows)
    return found


def screenshot_path(entry_id: str, filename: str) -> Optional[Path]:
    """Resolve a screenshot file path with directory traversal protection."""
    if "/" in filename or "\\" in filename or filename.startswith("."):
        return None
    p = SCREENSHOTS_DIR / entry_id / filename
    try:
        # Ensure resolved path stays within SCREENSHOTS_DIR
        p_resolved = p.resolve()
        if not str(p_resolved).startswith(str(SCREENSHOTS_DIR.resolve())):
            return None
        if not p_resolved.is_file():
            return None
        return p_resolved
    except (OSError, ValueError):
        return None


@_locked
def remove_custom_option(section: str, value: str) -> bool:
    """Remove a user-added chip. Defaults cannot be removed (return False)."""
    if section not in DEFAULT_OPTIONS:
        return False
    if value in DEFAULT_OPTIONS[section]:
        return False  # protect defaults
    user = _load_user_options()
    custom = user.get(section, [])
    if value not in custom:
        return False
    custom.remove(value)
    user[section] = custom
    _save_user_options(user)
    return True


# ── Trade grouping: cluster legs into spreads by order-id ─────────────────

def _signed_value(v: Any, effect: str) -> float:
    try:
        x = float(v or 0)
    except (TypeError, ValueError):
        return 0.0
    e = (effect or "").lower()
    if e == "debit":
        return -abs(x)
    if e == "credit":
        return abs(x)
    return x


def _parse_option_symbol(sym: str) -> Optional[dict]:
    """Parse OCC-style option symbol like 'AAPL  261218C00200000'.
    Returns {underlying, exp(YYMMDD), type(C/P), strike(float)} or None."""
    s = (sym or "").strip()
    if len(s) < 18:
        return None
    try:
        strike = int(s[-8:]) / 1000.0
        opt_type = s[-9]
        exp = s[-15:-9]
        underlying = s[:-15].strip()
        if opt_type not in ("C", "P") or not exp.isdigit() or not underlying:
            return None
        return {"underlying": underlying, "exp": exp,
                "type": opt_type, "strike": strike}
    except (ValueError, IndexError):
        return None


def _short_exp(exp_yymmdd: str) -> str:
    """260618 → 6/18/26"""
    if len(exp_yymmdd) != 6 or not exp_yymmdd.isdigit():
        return exp_yymmdd
    yy = exp_yymmdd[:2]
    mm = int(exp_yymmdd[2:4])
    dd = int(exp_yymmdd[4:6])
    return f"{mm}/{dd}/{yy}"


def _fmt_strike(s: float) -> str:
    return f"{s:.0f}" if s == int(s) else f"{s:g}"


# Everything the broker charges on a fill beside the commission. Index options (SPX, VIX …) carry a
# fee of their own.
_FEE_FIELDS = ("clearing-fees", "regulatory-fees", "proprietary-index-option-fees",
               "currency-conversion-fees", "other-charge")


def _fees_of(raw: dict) -> float:
    return sum(_signed_value(raw.get(k), raw.get(k + "-effect", "")) for k in _FEE_FIELDS if raw.get(k))


def _event_of(raw: dict) -> str:
    """'expired', 'assigned' or 'exercised' when the option ended without an order, else ''."""
    sub = (raw.get("transaction-sub-type") or "") + " " + (raw.get("action") or "")
    return ("expired" if "Expir" in sub else "assigned" if "Assign" in sub
            else "exercised" if "Exercis" in sub else "")


def _units(quantities: list[float]) -> float:
    """How many spreads the legs make: 5 and 5 are five, a 1-2-1 butterfly is one. Legs without a
    common ratio (several orders joined into one trade) count as the largest leg."""
    whole = [round(q) for q in quantities if q > 0]
    if not whole:
        return 0.0
    most = max(quantities)
    if any(abs(q - w) > 1e-6 for q, w in zip((q for q in quantities if q > 0), whole)):
        return most
    one = math.gcd(*whole)
    return float(one) if most / one <= 4 else most


def _make_cluster(order_id: Any, leg_txs: list[dict]) -> Optional[dict]:
    """Aggregate same-order-id transactions into one spread cluster.
    Multiple fills on the same leg (e.g. broker split 2+3) collapse together.
    """
    if not leg_txs:
        return None
    legs_by_key: dict[tuple, dict] = {}
    for raw in leg_txs:
        sym = (raw.get("symbol", "") or "").strip()
        action = raw.get("action", "") or ""
        if not sym or not action:
            continue
        key = (sym, action)
        leg = legs_by_key.setdefault(key, {
            "symbol": sym, "action": action, "quantity": 0.0,
            "value": 0.0, "commission": 0.0, "fees": 0.0, "price": 0.0, "multiplier": _shares_per(raw),
            "_first_at": raw.get("executed-at", ""),
        })
        leg["quantity"] += float(raw.get("quantity", 0) or 0)
        leg["value"] += _signed_value(raw.get("value"), raw.get("value-effect", ""))
        leg["commission"] += _signed_value(raw.get("commission"), raw.get("commission-effect", ""))
        leg["fees"] += _fees_of(raw)
        # an order that filled at several prices cost their average
        try:
            leg["price"] += float(raw.get("price", 0) or 0) * float(raw.get("quantity", 0) or 0)
        except (TypeError, ValueError):
            pass

    legs: list[dict] = []
    for (sym, action), leg in legs_by_key.items():
        info = _parse_option_symbol(sym) or {}
        legs.append({
            "symbol": sym,
            "action": action,
            "underlying": info.get("underlying", sym.split()[0] if sym.split() else ""),
            "type": info.get("type", ""),
            "exp": info.get("exp", ""),
            "strike": info.get("strike", 0.0),
            "quantity": leg["quantity"],
            "price": round(leg["price"] / leg["quantity"], 4) if leg["quantity"] else 0.0,
            "multiplier": leg["multiplier"],
            "value": leg["value"],
            "commission": leg["commission"],
            "fees": leg["fees"],
        })
    if not legs:
        return None

    # The broker's own name for what is traded: weekly index options are SPXW by symbol and SPX by name,
    # and charts, prices and the other pages know only SPX.
    underlying = leg_txs[0].get("underlying-symbol") or legs[0]["underlying"]
    is_open = all("Open" in l["action"] for l in legs)
    is_close = all(("Close" in l["action"]) or ("Expir" in l["action"]) for l in legs)
    qty = _units([l["quantity"] for l in legs])
    executed_at = min(l.get("_first_at", "") or leg_txs[0].get("executed-at", "")
                       for l in legs_by_key.values()) if legs_by_key else leg_txs[0].get("executed-at", "")

    cluster = {
        "order_id": order_id,
        "executed_at": executed_at,
        "underlying": underlying,
        "is_open": is_open,
        "is_close": is_close,
        "closed_by": next((e for e in map(_event_of, leg_txs) if e), "") if is_close else "",
        "legs": legs,
        "quantity": qty,
        "net_value": round(sum(l["value"] for l in legs), 2),
        "commission": round(sum(l["commission"] for l in legs), 2),
        "fees": round(sum(l["fees"] for l in legs), 2),
    }
    cluster["strategy"] = _classify_cluster(cluster)
    cluster["spread_label"] = _spread_label(cluster)
    cluster["direction"] = _direction(cluster)
    cluster["signature"] = _cluster_signature(cluster)
    return cluster


def _classify_cluster(cluster: dict) -> str:
    legs = cluster["legs"]
    n = len(legs)
    if n == 0:
        return "Empty"
    if n == 1:
        l = legs[0]
        side = "Long" if "Buy" in l["action"] else "Short"
        return f"{side} {l['type'] or 'Option'}"
    if n == 2:
        l0, l1 = sorted(legs, key=lambda x: (x["strike"], x["exp"]))
        same_exp = l0["exp"] == l1["exp"] and l0["exp"]
        same_type = l0["type"] == l1["type"]
        if same_exp and same_type:
            return f"Vertical {l0['type']}"
        if same_exp and not same_type:
            return "Straddle" if l0["strike"] == l1["strike"] else "Strangle"
        if not same_exp and l0["strike"] == l1["strike"]:
            return "Calendar"
        return "Diagonal"
    if n == 3:
        return "Butterfly"
    if n == 4:
        types = sorted([l["type"] for l in legs])
        if types == ["C", "C", "P", "P"]:
            # Check if Iron Butterfly (matching middle strikes) vs Iron Condor
            calls = sorted([l for l in legs if l["type"] == "C"], key=lambda x: x["strike"])
            puts = sorted([l for l in legs if l["type"] == "P"], key=lambda x: x["strike"])
            if calls and puts and calls[0]["strike"] == puts[-1]["strike"]:
                return "Iron Butterfly"
            return "Iron Condor"
        return f"{n}-leg"
    return f"{n}-leg"


def _spread_label(cluster: dict) -> str:
    legs = cluster["legs"]
    if not legs:
        return ""
    if len(legs) == 1:
        l = legs[0]
        return f"{_fmt_strike(l['strike'])}{l['type']} {_short_exp(l['exp'])}"
    if len(legs) == 2:
        l0, l1 = sorted(legs, key=lambda x: x["strike"])
        if l0["type"] == l1["type"] and l0["exp"] == l1["exp"]:
            return f"{_fmt_strike(l0['strike'])}/{_fmt_strike(l1['strike'])}{l0['type']} {_short_exp(l0['exp'])}"
        if l0["exp"] == l1["exp"]:
            return f"{_fmt_strike(l0['strike'])}{l0['type']}+{_fmt_strike(l1['strike'])}{l1['type']} {_short_exp(l0['exp'])}"
        # different exp
        return f"{_fmt_strike(l0['strike'])}{l0['type']} {_short_exp(l0['exp'])}/{_short_exp(l1['exp'])}"
    if len(legs) == 4:
        srt = sorted(legs, key=lambda x: x["strike"])
        parts = [f"{_fmt_strike(l['strike'])}{l['type']}" for l in srt]
        return "/".join(parts) + f" {_short_exp(srt[0]['exp'])}"
    parts = [f"{_fmt_strike(l['strike'])}{l['type']}"
             for l in sorted(legs, key=lambda x: x["strike"])]
    return "/".join(parts) + f" {_short_exp(legs[0]['exp'])}"


def _direction(cluster: dict) -> str:
    """BULL / BEAR / NEUTRAL / ?  — only meaningful for *open* clusters."""
    legs = cluster["legs"]
    if not legs or not cluster.get("is_open"):
        return ""
    if len(legs) == 1:
        l = legs[0]
        is_buy = "Buy" in l["action"]
        if l["type"] == "C":
            return "BULL" if is_buy else "BEAR"
        if l["type"] == "P":
            return "BEAR" if is_buy else "BULL"
        return ""
    if len(legs) == 2 and legs[0]["exp"] == legs[1]["exp"] and legs[0]["type"] == legs[1]["type"]:
        srt = sorted(legs, key=lambda x: x["strike"])
        buy_lower = "Buy" in srt[0]["action"]
        if srt[0]["type"] == "C":
            # Buy lower call = Bull Call Debit; Buy higher call = Bear Call Credit
            return "BULL" if buy_lower else "BEAR"
        # Puts: Buy lower (=sell higher) = Bull Put Credit; Buy higher = Bear Put Debit
        return "BULL" if buy_lower else "BEAR"
    strat = cluster.get("strategy", "")
    if strat in ("Iron Condor", "Iron Butterfly", "Straddle", "Strangle"):
        return "NEUTRAL"
    return ""


def _cluster_signature(cluster: dict) -> str:
    """Stable hashable signature of the *legs* (strike+exp+type set) — used to
    pair an open cluster with its close cluster regardless of order-id."""
    sig = sorted(((l.get("strike") or 0.0), l.get("exp") or "", l.get("type") or "")
                  for l in cluster["legs"])
    # We don't include action — opens become closes when the trade is closed.
    return "|".join(f"{_fmt_strike(s)}{t}{e}" for s, e, t in sig)


# ── 同票同天「合并成一单」(可逆;只重写开仓 tx 的 order-id,复用全部聚类逻辑)──
def load_merge_keys() -> set:
    """{(ticker, open_date)} —— 作者要合并的组。文件缺/坏 → 空集。"""
    try:
        data = json.loads(MERGES_PATH.read_text(encoding="utf-8"))
        return {(str(k[0]).upper(), str(k[1])) for k in data if len(k) == 2}
    except Exception:
        return set()


def save_merge_keys(keys) -> None:
    _write_json(MERGES_PATH, sorted([list(k) for k in keys]))


@_locked
def add_merge(ticker: str, open_date: str) -> set:
    keys = load_merge_keys(); keys.add((str(ticker).upper(), str(open_date))); save_merge_keys(keys); return keys


@_locked
def remove_merge(ticker: str, open_date: str) -> set:
    keys = load_merge_keys(); keys.discard((str(ticker).upper(), str(open_date))); save_merge_keys(keys); return keys


def _apply_open_merges(transactions_raw: list[dict], keys: set = None) -> list[dict]:
    """把命中 (ticker, open_date) 的**开仓** tx 重写到共享 order-id,使它们聚成一单。
    只动开仓、不动平仓(平仓按腿 FIFO 自然分摊);原始数据不变(返回新列表)。可逆:
    去掉 merge key 后重同步即拆回。"""
    keys = keys if keys is not None else load_merge_keys()
    if not keys:
        return transactions_raw
    out = []
    for raw in transactions_raw:
        action = raw.get("action") or ""
        sym = (raw.get("symbol") or "")
        und = (raw.get("underlying-symbol") or (sym.split()[0] if sym.split() else "")).upper()
        date = trading_day(raw.get("executed-at") or "")
        if "Open" in action and (und, date) in keys:
            raw = {**raw, "order-id": f"_merged_{und}_{date}"}
        out.append(raw)
    return out


def _group_clusters(transactions_raw: list[dict]) -> list[dict]:
    """Group option fills by order-id → one cluster per spread order, oldest first.

    A roll is one order that closes one contract and opens another: it gives two clusters, or the old
    trade would stay open forever and the new one would never show up."""
    fills = [t for t in transactions_raw if (t.get("instrument-type") or "") == "Equity Option"]
    bought = {}      # symbol → whether it was bought to open, for the events below
    for t in fills:
        if "Open" in (t.get("action") or ""):
            bought[(t.get("symbol") or "").strip()] = "Buy" in t["action"]
    by_order: dict[Any, list[dict]] = defaultdict(list)
    for raw in fills:
        action, sym = raw.get("action") or "", (raw.get("symbol") or "").strip()
        if "Open" not in action and "Close" not in action:
            # An expiration or assignment comes without an action, only with a sub-type.
            if not _event_of(raw) or sym not in bought:
                continue
            action = "Sell to Close" if bought[sym] else "Buy to Close"
            raw = {**raw, "action": action}
        oid = raw.get("order-id")
        if oid is None:
            # Fall back: treat each tx as its own "order" so we don't drop it
            oid = f"_solo_{raw.get('id', id(raw))}"
        by_order[(oid, "Open" in action)].append(raw)

    clusters = [c for (oid, _), txs in by_order.items() if (c := _make_cluster(oid, txs))]
    clusters.sort(key=lambda c: c.get("executed_at", ""))
    return clusters


def _leg_key(leg: dict) -> tuple:
    """Stable hashable identity of a single leg (regardless of buy/sell direction). With the root of the
    symbol: SPX and SPXW options can share a strike and a day."""
    return (
        ((leg.get("symbol") or "").split() or [""])[0],
        round(float(leg.get("strike") or 0), 4),
        leg.get("exp") or "",
        leg.get("type") or "",
    )


def _in_order(now: list[dict], open_bundles: list[dict]) -> list[dict]:
    """The orders of one moment in the order in which they can have happened. Many records have a day and no time.
    What closes something that is held goes first. What is opened and closed again has to be opened first, or the
    closing finds nothing and the record stays open for good. inOrder() in dashboard.html does the same."""
    if len(now) < 2:
        return now
    left: Counter = Counter()
    for bundle in open_bundles:
        left.update(bundle["leg_remaining"])
    first, late = [], []
    for c in now:
        if c["is_open"]:
            continue
        need = Counter()
        for l in c["legs"]:
            need[_leg_key(l)] += float(l["quantity"] or 0)
        if all(left[k] >= q - 1e-9 for k, q in need.items()):
            left.subtract(need)
            first.append(c)
        else:
            late.append(c)
    side = lambda l: (_leg_key(l), "Buy" in l["action"])
    gone = {(k, not buy) for c in late for k, buy in map(side, c["legs"])}
    soon = [c for c in now if c["is_open"] and gone & {side(l) for l in c["legs"]}]
    return first + soon + late + [c for c in now if c["is_open"] and c not in soon]


def group_trades(transactions_raw: list[dict]) -> list[dict]:
    """Cluster legs by order-id into spreads, then track close fills *per leg*
    against open positions.

    Why per-leg: brokers sometimes split a spread close into two single-leg
    orders (different order-ids, sometimes seconds apart). A
    cluster-signature pairing fails on that pattern; per-leg accounting still
    drains the right open position correctly.
    """
    clusters = _group_clusters(transactions_raw)

    # Bucket clusters by underlying — closes can hit any earlier open of the
    # same underlying that still has the matching leg open.
    by_underlying: dict[str, list[dict]] = defaultdict(list)
    for c in clusters:
        by_underlying[c["underlying"]].append(c)

    trades = []
    for underlying, bucket in by_underlying.items():
        # Each bundle: {open, closes:[partial_close_cluster, ...],
        #               leg_remaining: {leg_key → qty open},
        #               total_remaining: float}
        open_bundles: list[dict] = []
        moments = itertools.groupby(bucket, key=lambda c: c.get("executed_at", ""))      # time-sorted
        for c in (c for _, now in moments for c in _in_order(list(now), open_bundles)):
            if c["is_open"]:
                rem = {_leg_key(l): float(l["quantity"] or 0) for l in c["legs"]}
                open_bundles.append({
                    "open": c,
                    "closes": [],
                    "leg_remaining": rem,
                    "total_remaining": c["quantity"],
                })
            elif c["is_close"]:
                # For each close-leg, FIFO-drain matching open-legs across
                # all open bundles.
                # Track per-bundle attribution so we can build a partial
                # close cluster proportional to what each bundle absorbed.
                attrib: dict[int, dict[tuple, float]] = defaultdict(
                    lambda: defaultdict(float))
                for cl in c["legs"]:
                    lk = _leg_key(cl)
                    qty_left = float(cl["quantity"] or 0)
                    for i, bundle in enumerate(open_bundles):
                        if qty_left <= 1e-9:
                            break
                        avail = bundle["leg_remaining"].get(lk, 0)
                        if avail <= 1e-9:
                            continue
                        take = min(avail, qty_left)
                        bundle["leg_remaining"][lk] = avail - take
                        # Update aggregate spread quantity remaining = max
                        # leg_remaining (keeps consistency for label display)
                        bundle["total_remaining"] = max(
                            bundle["leg_remaining"].values()) if bundle["leg_remaining"] else 0
                        attrib[i][lk] += take
                        qty_left -= take
                # Build a partial close cluster per bundle
                for bundle_idx, leg_takes in attrib.items():
                    bundle = open_bundles[bundle_idx]
                    bundle["closes"].append(_partial_close(c, leg_takes))
                # Sweep fully-closed bundles
                still_open = []
                for bundle in open_bundles:
                    fully_closed = (
                        bundle["closes"] and
                        all(q <= 1e-9 for q in bundle["leg_remaining"].values())
                    )
                    if fully_closed:
                        trades.append(_finalize_trade(bundle))
                    else:
                        still_open.append(bundle)
                open_bundles = still_open
        # Anything left is still open
        for bundle in open_bundles:
            trades.append(_finalize_trade(bundle))

    trades.sort(key=lambda t: t.get("open_at", ""), reverse=True)
    # Two equal orders filled in the same second would share one id, and then one record.
    seen: Counter = Counter()
    for t in reversed(trades):
        seen[t["trade_id"]] += 1
        if seen[t["trade_id"]] > 1:
            t["trade_id"] += f"|{seen[t['trade_id']]}"
    return trades


def _partial_close(close_cluster: dict, leg_takes: dict[tuple, float]) -> dict:
    """Build a cluster representing only the `leg_takes` portion of
    close_cluster, attributed to one open bundle. Per-leg quantity-scaled."""
    scaled_legs = []
    total_take_qty = 0.0
    for l in close_cluster["legs"]:
        lk = _leg_key(l)
        take = leg_takes.get(lk, 0)
        if take <= 1e-9:
            continue
        leg_full = float(l["quantity"] or take or 1.0)
        leg_scale = take / leg_full if leg_full else 1.0
        sl = dict(l)
        sl["quantity"] = take
        sl["value"] = round(l["value"] * leg_scale, 4)
        sl["commission"] = round(l["commission"] * leg_scale, 4)
        sl["fees"] = round(l["fees"] * leg_scale, 4)
        scaled_legs.append(sl)
        total_take_qty = max(total_take_qty, take)
    scaled = dict(close_cluster)
    scaled["quantity"] = total_take_qty
    scaled["legs"] = scaled_legs
    scaled["net_value"] = round(sum(l["value"] for l in scaled_legs), 2)
    scaled["commission"] = round(sum(l["commission"] for l in scaled_legs), 4)
    scaled["fees"] = round(sum(l["fees"] for l in scaled_legs), 4)
    return scaled


def _net_credit_per_spread(cluster: dict) -> float:
    """Return per-spread cost in option-quote dollars (positive = credit, negative = debit).
    Uses leg prices: sum of (price * sign) where Buy = -1, Sell = +1.
    """
    if not cluster["legs"]:
        return 0.0
    qty = cluster["quantity"] or 1.0
    # cluster.net_value is total $ for whole order — divide by qty to get per-spread.
    # net_value already has effect-sign baked in (debit negative, credit positive).
    return round(cluster["net_value"] / qty, 4)


def _merge_split_close_clusters(closes: list[dict], window_sec: int = 300) -> list[dict]:
    """Merge close clusters that TastyTrade split into per-leg orders.

    When a broker fills a spread close as two separate single-leg orders
    (different order-ids, but seconds apart), `group_clusters` keeps them
    separate. To the *user* it was one close action — merge them so each
    appears as ONE partial-close cluster.

    Heuristic: two clusters merge iff
      - their executed_at timestamps are within `window_sec` of each other
      - their leg sets are DISJOINT (they cover different legs of the spread)
    """
    if len(closes) <= 1:
        return closes
    closes = sorted(closes, key=lambda c: c.get("executed_at") or "")
    out: list[dict] = []
    i = 0
    while i < len(closes):
        cur = dict(closes[i])
        cur_leg_keys = {_leg_key(l) for l in cur.get("legs") or []}
        j = i + 1
        while j < len(closes):
            nxt = closes[j]
            t1 = cur.get("executed_at") or ""
            t2 = nxt.get("executed_at") or ""
            if not t1 or not t2:
                break
            try:
                # parse ISO timestamps (Z or +00:00 — both supported by fromisoformat
                # after stripping trailing Z)
                from datetime import datetime as _dt
                _to_dt = lambda s: _dt.fromisoformat(s.replace("Z", "+00:00"))
                gap = abs((_to_dt(t2) - _to_dt(t1)).total_seconds())
            except Exception:
                break
            if gap > window_sec:
                break
            nxt_leg_keys = {_leg_key(l) for l in nxt.get("legs") or []}
            if cur_leg_keys & nxt_leg_keys and t1 != t2:
                # same leg in both → not a split; they're real separate fills. At the very same
                # moment they are one event all the same (half a position assigned, half expired),
                # and two records could not be told apart.
                break
            # Merge nxt into cur
            cur["legs"] = list(cur["legs"]) + list(nxt["legs"])
            cur["net_value"] = round(float(cur.get("net_value") or 0)
                                     + float(nxt.get("net_value") or 0), 2)
            cur["commission"] = round(float(cur.get("commission") or 0)
                                      + float(nxt.get("commission") or 0), 4)
            cur["fees"] = round(float(cur.get("fees") or 0)
                                + float(nxt.get("fees") or 0), 4)
            cur["closed_by"] = cur.get("closed_by") or nxt.get("closed_by") or ""
            cur["order_ids"] = _orders(cur) + [x for x in _orders(nxt) if x not in _orders(cur)]
            # Use the LATER timestamp so cluster_close_at reflects when the
            # whole close completed.
            if t2 > t1:
                cur["executed_at"] = t2
            cur_leg_keys |= nxt_leg_keys
            j += 1
        out.append(cur)
        i = j
    return out


def _orders(cluster: dict) -> list:
    return cluster.get("order_ids") or [x for x in [cluster.get("order_id")] if x]


def _finalize_trade(bundle: dict) -> dict:
    """Build the final trade dict from one open cluster + matched close clusters."""
    # Merge any TT-split closes (e.g. spread close filled as 2 single-leg orders)
    # before any downstream logic sees them — both PnL math and per-cluster
    # close entries should treat a split as one logical close.
    bundle["closes"] = _merge_split_close_clusters(bundle.get("closes") or [])
    o = bundle["open"]
    closes = bundle["closes"]
    open_legs = o["legs"]
    underlying = o["underlying"]
    # Closed spreads, counted in the units of the opening order
    opened = {_leg_key(l): float(l["quantity"] or 0) for l in open_legs}
    for c in closes:
        part = defaultdict(float)
        for l in c["legs"]:
            part[_leg_key(l)] += float(l["quantity"] or 0) / (opened.get(_leg_key(l)) or 1.0)
        c["quantity"] = round(max(part.values(), default=0) * o["quantity"], 6)

    open_at = o["executed_at"]
    open_qty = o["quantity"]
    open_per_spread = _net_credit_per_spread(o)
    open_strategy = o["strategy"]
    open_label = o["spread_label"]
    direction = o["direction"]
    sig = o["signature"]

    # PnL: open net + sum close nets + commissions/fees on both sides
    gross = o["net_value"] + sum(c["net_value"] for c in closes)
    fees = (o["commission"] + o["fees"]
            + sum(c["commission"] + c["fees"] for c in closes))
    net_pnl = round(gross + fees, 2)

    # If this trade is fully closed, the most recent close gives close_at + price
    leg_rem = bundle.get("leg_remaining") or {}
    fully_closed = (len(closes) > 0 and
                     all(q <= 1e-9 for q in leg_rem.values()))
    closed = fully_closed
    close_at = closes[-1]["executed_at"] if closes else ""
    close_action_summary = closes[-1]["legs"][0]["action"] if closes and closes[-1]["legs"] else ""
    close_per_spread = _net_credit_per_spread(closes[-1]) if closes else 0.0

    # Multi-leg display fields
    open_action = "Open " + open_strategy
    return {
        "trade_id": f"{underlying}|{sig}|{open_at}|{open_qty:g}",
        "order_id": o.get("order_id"),
        "ticker": underlying,
        "underlying": underlying,
        "spread_label": open_label,
        "strategy": open_strategy,
        "direction": direction,
        "signature": sig,
        "symbol": ", ".join(sorted(set(l["symbol"] for l in open_legs))),
        "open_date": trading_day(open_at),
        "open_at": open_at,
        "close_date": trading_day(close_at),
        "close_at": close_at,
        "status": "closed" if closed else "open",
        "open_action": open_action,
        "close_action": ("Close " + open_strategy) if closes else "",
        "quantity": open_qty,                    # spread quantity
        "open_price": open_per_spread,           # per-spread net
        "close_price": close_per_spread,
        "gross_pnl": round(gross, 2),
        "commissions": round(o["commission"] + sum(c["commission"] for c in closes), 2),
        "fees": round(o["fees"] + sum(c["fees"] for c in closes), 2),
        "net_pnl": net_pnl,
        "open_legs": open_legs,
        "close_clusters": closes,
    }


# ── Entry generation from grouped trades ──────────────────────────────────

def _legs_summary(legs: list[dict]) -> list[dict]:
    """Compact leg list for storage/display in the entry."""
    out = []
    for l in legs:
        out.append({
            "action": l.get("action"),
            "symbol": l.get("symbol"),
            "type": l.get("type"),
            "strike": l.get("strike"),
            "exp": l.get("exp"),
            "quantity": l.get("quantity"),
            "price": l.get("price"),
            # only where it is not the usual 100: what a split or a spin-off left behind
            **({"multiplier": l["multiplier"]} if (l.get("multiplier") or 100) != 100 else {}),
        })
    return out


def _new_open_entry(trade: dict) -> dict:
    """Build a pending Open Entry skeleton for a trade (spread-level)."""
    return {
        "id": "open-" + uuid.uuid4().hex[:12],
        "trade_id": trade["trade_id"],
        "order_id": trade.get("order_id"),      # with the closing orders it tells a roll from two trades held together
        "created_at": datetime.datetime.now().isoformat(),
        "updated_at": "",
        "status": "pending",
        # Auto-filled (read-only in UI) — spread-level
        "ticker": trade["underlying"],
        "strategy": trade["strategy"],          # e.g. "Vertical C", "Iron Condor"
        "spread_label": trade["spread_label"],  # e.g. "44/46C 6/18/26"
        "direction": trade["direction"],        # BULL / BEAR / NEUTRAL
        "symbol": trade["symbol"],              # comma-joined leg symbols
        "open_date": trade["open_date"],
        "open_at": trade["open_at"],
        "open_action": trade["open_action"],
        "quantity": trade["quantity"],          # number of spreads
        "open_price": trade["open_price"],      # per-spread net debit/credit
        "trade_closed": trade.get("status") == "closed",
        "legs": _legs_summary(trade.get("open_legs") or []),
        # User-filled fields (initially empty)
        "logic_type": [],
        "is_earnings_bet": None,
        "signal_sources": [],
        "confidence": None,
        "checklist": [],          # checked items
        "emotion": {},            # {key: 1-10}
        "one_line_thesis": "",
        "notes": "",
        # Greeks/IV/POP at open — auto-computed via Black-Scholes (or
        # broker-fetched for new opens; see journal_greeks.compute_entry_greeks).
        "pop_at_open":   None,    # % probability of profit (0-100)
        "iv_at_open":    None,    # % implied vol of the spread
        "delta_at_open": None,    # net delta of the spread
        "theta_at_open": None,    # net theta of the spread
        "gamma_at_open": None,    # net gamma of the spread
        "vega_at_open":  None,    # net vega of the spread
        "spot_at_open":  None,    # underlying price at open
    }


def _cluster_pnl(trade: dict, cluster: dict) -> tuple[float, float]:
    """Per-cluster (gross_pnl, net_pnl): what this close brought in, plus the share of the opening
    that belongs to the contracts it closed.

    The share is taken leg by leg. Closing the two legs of a spread on different days used to count
    the whole opening twice."""
    opened = {_leg_key(l): l for l in trade.get("open_legs") or []}
    gross = fees = 0.0
    for l in cluster.get("legs") or []:
        o = opened.get(_leg_key(l))
        share = float(l.get("quantity") or 0) / float(o["quantity"]) if o and o.get("quantity") else 0.0
        gross += float(l.get("value") or 0) + (o["value"] * share if o else 0.0)
        fees += float(l.get("commission") or 0) + float(l.get("fees") or 0)
        fees += (o["commission"] + o["fees"]) * share if o else 0.0
    return round(gross, 2), round(gross + fees, 2)


def _new_close_entry(trade: dict, open_entry_id: str, cluster_idx: int = -1) -> dict:
    """Build a pending Close Entry skeleton for one close cluster.

    cluster_idx selects which close cluster this entry represents (default last).
    A trade can have multiple close clusters (partial closes); each gets its
    own close entry, so the user can reflect on every close decision
    independently.
    """
    closes = trade.get("close_clusters") or []
    cluster = closes[cluster_idx] if closes else {}
    cluster_legs = _legs_summary(cluster.get("legs") or [])
    cluster_qty = float(cluster.get("quantity") or trade.get("quantity") or 0)
    cluster_close_at = cluster.get("executed_at") or trade.get("close_at") or ""
    cluster_close_date = trading_day(cluster_close_at) if cluster_close_at else trade.get("close_date", "")
    cluster_per_spread = _net_credit_per_spread(cluster) if cluster else trade.get("close_price", 0)
    gross_pnl, net_pnl = _cluster_pnl(trade, cluster) if cluster else (trade.get("gross_pnl", 0), trade.get("net_pnl", 0))
    if trade.get("status") == "closed" and closes and cluster is closes[-1]:
        # the last part takes the rounding, so that the parts add up to the trade to the cent
        before = [_cluster_pnl(trade, c) for c in closes[:-1]]
        gross_pnl = round(trade["gross_pnl"] - sum(g for g, _ in before), 2)
        net_pnl = round(trade["net_pnl"] - sum(n for _, n in before), 2)
    return {
        "id": "close-" + uuid.uuid4().hex[:12],
        "trade_id": trade["trade_id"],
        "open_entry_id": open_entry_id,
        # cluster_close_at uniquely identifies WHICH close cluster of this
        # trade this entry is for. Two entries can share trade_id but must
        # differ on cluster_close_at.
        "cluster_close_at": cluster_close_at,
        "order_ids": _orders(cluster),
        "created_at": datetime.datetime.now().isoformat(),
        "updated_at": "",
        "status": "pending",
        # Auto-filled (spread-level, cluster-scoped where applicable)
        "ticker": trade["underlying"],
        "strategy": trade["strategy"],
        "spread_label": trade["spread_label"],
        "direction": trade["direction"],
        "symbol": trade["symbol"],
        "open_date": trade["open_date"],
        "close_date": cluster_close_date,
        "net_pnl": net_pnl,
        "gross_pnl": gross_pnl,
        "close_action": trade["close_action"],
        "closed_by": cluster.get("closed_by") or "",     # expired / assigned / exercised, or "" for an order
        # False while part of the position is still held: this entry is then one of several to come
        "trade_closed": trade.get("status") == "closed",
        "close_no": [(cluster_idx % len(closes)) + 1, len(closes)] if closes else [1, 1],
        "quantity": cluster_qty,
        "open_price": trade["open_price"],
        "close_price": cluster_per_spread,
        "close_legs": cluster_legs,
        # User-filled
        "close_logic": [],          # multi-select: stop loss / take profit / etc
        "followed_checklist": None,
        "followed_plan": None,
        "rule_changes_midway": [],  # multi-select
        "process_score": None,      # 1-10
        "decision_still_valid": None,  # fully / partially / not_at_all
        "quadrant": None,           # good_dec_good_res / good_dec_bad_res / etc
        "mistakes_made": [],        # multi-select — only on close
        "lesson_learned": "",
        # Greeks/IV/POP at close — same fields as open, captured for the
        # close timestamp so the user can see how the spread aged.
        "pop_at_close":   None,
        "iv_at_close":    None,
        "delta_at_close": None,
        "theta_at_close": None,
        "gamma_at_close": None,
        "vega_at_close":  None,
        "spot_at_close":  None,
        # worked out from the opening legs every time, never by hand
        **_econ_for_pair({"legs": trade.get("open_legs"), "open_date": trade["open_date"]}),
    }


_OPEN_USER_FIELDS = (
    "logic_type", "is_earnings_bet", "signal_sources", "confidence",
    "checklist", "emotion", "one_line_thesis", "notes", "screenshots",
    "pop_at_open", "iv_at_open",
    "delta_at_open", "theta_at_open", "gamma_at_open", "vega_at_open",
    "spot_at_open", "open_price",
    "status", "updated_at",
)
_CLOSE_USER_FIELDS = (
    "close_logic", "followed_checklist", "followed_plan",
    "rule_changes_midway", "process_score", "decision_still_valid",
    "quadrant", "mistakes_made", "lesson_learned", "screenshots",
    "pop_at_close", "iv_at_close",
    "delta_at_close", "theta_at_close", "gamma_at_close", "vega_at_close",
    "spot_at_close", "close_price",
    "status", "updated_at",
)
# What only the user can know. A record that has any of it is never thrown away.
_WRITTEN = {
    "open": ("logic_type", "is_earnings_bet", "signal_sources", "confidence", "checklist", "emotion",
             "one_line_thesis", "notes", "screenshots"),
    "close": ("close_logic", "followed_checklist", "followed_plan", "rule_changes_midway", "process_score",
              "decision_still_valid", "quadrant", "mistakes_made", "lesson_learned", "screenshots"),
}


def _has_writing(entry: dict, side: str) -> bool:
    return any(entry.get(k) not in (None, "", [], {}) for k in _WRITTEN[side])


def _legacy_open_at(entry: dict) -> str:
    """Recover the open timestamp from a legacy entry — either from `open_at`
    or by parsing the legacy trade_id format `<symbol>|<open_at_iso>|<qty>`."""
    if entry.get("open_at"):
        return entry["open_at"]
    tid = entry.get("trade_id") or ""
    parts = tid.split("|")
    if len(parts) >= 2:
        return parts[1]
    return ""


def _migrate_legacy_open(entry: dict, trades_by_id: dict, trades_by_open_at: dict) -> Optional[str]:
    """If the entry's trade_id no longer matches any trade (the order went on filling, orders were
    merged, or the entry dates from when records were per leg), find the trade that was opened at
    the same moment with the same contracts. Returns the new trade_id or None.
    """
    if entry.get("trade_id") in trades_by_id:
        return entry["trade_id"]
    open_at = _legacy_open_at(entry)
    if not open_at:
        return None
    mine = {x.strip() for x in (entry.get("symbol") or "").split(",") if x.strip()}
    same_ticker = [t for t in trades_by_open_at.get(open_at, []) if t.get("underlying") == entry.get("ticker")
                   or mine & {l.get("symbol") for l in t.get("open_legs", [])}]
    # Two orders of one ticker can fill in the same second: the one that shares most contracts.
    best = max(same_ticker, key=lambda t: len(mine & {l.get("symbol") for l in t.get("open_legs", [])}), default=None)
    return best["trade_id"] if best else None


def _shares_per(t: dict) -> float:
    """How many shares one contract stands for: 100, or what a split or a spin-off made of it (150, 10, 104.6).
    The manual ledger says so; a broker's row shows it by its amount."""
    num = lambda k: abs(float(t.get(k) or 0))
    try:
        if num("multiplier"):
            return num("multiplier")
        if not _parse_option_symbol(t.get("symbol") or ""):
            return 1.0
        paid = num("value") / num("price") / num("quantity")
    except (TypeError, ValueError, ZeroDivisionError):
        return 100.0
    return paid if paid and abs(paid / 100 - 1) > 0.01 else 100.0


def _split_into(c: dict, o: dict, sure: bool) -> bool:
    """Is `o` what became of `c` in a split? The same shares, or an option of the same day and kind, long if it was
    long. When `sure`, all of it has to cost the same to exercise as before: the strike goes down as the shares it is
    for go up."""
    if ("Sell" in (c.get("action") or "")) == ("Sell" in (o.get("action") or "")):
        return False
    a, b = (_parse_option_symbol((t.get("symbol") or "").strip()) for t in (c, o))
    if not a or not b:
        return not a and not b and c.get("symbol") == o.get("symbol")
    before, now = (x["strike"] * float(t["quantity"]) * _shares_per(t) for x, t in ((a, c), (b, o)))
    return (a["exp"], a["type"]) == (b["exp"], b["type"]) and (not sure or (now > 0 and abs(before / now - 1) < 0.01))


def _apply_forward_splits(transactions: list[dict]) -> list[dict]:
    """Make a position that went through a stock split one position again.

    A broker writes two 'Receive Deliver / Forward Split' rows for each contract: the old one is closed and the new
    one opened, in the same second and for the same money. Both rows go. What is closed later is put back into the
    terms it was opened in (ten 90 calls sold at 40 are the one 900 call of before, sold at 400; an 80 call on 150
    shares sold at 25 is the 120 call on 100 shares sold at 37.50), so that the record keeps the strike and the
    quantity of the day it was opened. Only as many as came out of the split: what was
    bought afterwards keeps its own strike, and is never touched itself. undoSplits() in dashboard.html does the same."""
    num = lambda t, k: float(t.get(k) or 0)
    # From the lowest strike up: a split keeps strikes in their order, so of two new rows that fit, the lower one is right
    strike = lambda t: (_parse_option_symbol(t.get("symbol") or "") or {}).get("strike", 0.0)
    rows = sorted((t for t in transactions if t.get("transaction-sub-type") == "Forward Split"), key=strike)
    splits, used = [], set()
    old = [t for t in rows if "Close" in (t.get("action") or "") and num(t, "quantity") > 0]
    # First by the contract, because two legs can be worth the same. Then the money has to do, if only one row has it.
    for c, sure in [(c, True) for c in old] + [(c, False) for c in old]:
        if id(c) in used:
            continue
        same = [o for o in rows if id(o) not in used and "Open" in (o.get("action") or "") and num(o, "quantity") > 0
                and o.get("underlying-symbol") == c.get("underlying-symbol") and (o.get("executed-at") or "")[:19] == (c.get("executed-at") or "")[:19]
                and abs(num(o, "value") - num(c, "value")) < 0.005 and _split_into(c, o, sure)]
        if same and (sure or len(same) == 1):
            o, size = same[0], _shares_per(c)
            n = num(o, "quantity") / num(c, "quantity")
            used |= {id(c), id(o)}
            splits.append({"from": c["symbol"], "to": o["symbol"], "n": n, "worth": n * _shares_per(o) / size, "size": size,
                           "left": num(o, "quantity"), "at": o.get("executed-at") or ""})
    if not splits:
        return transactions
    splits.sort(key=lambda s: s["at"], reverse=True)      # the last one first: a contract can go through two splits
    out: list[dict] = []

    def part(t: dict, q: float, of: float) -> dict:
        new = {**t, "quantity": str(q)}
        for k in ("value", "net-value", "commission", *_FEE_FIELDS):
            if new.get(k) not in (None, ""):
                new[k] = str(float(new[k]) * q / of)
        return new

    def add(t: dict, before: str = "9999") -> None:
        at = t.get("executed-at") or ""
        s = None if "Open" in (t.get("action") or "") else next(
            (s for s in splits if s["to"].strip() == (t.get("symbol") or "").strip() and s["at"] <= at and s["at"] < before and s["left"] > 1e-9), None)
        if s is None:
            out.append(t)
            return
        whole = num(t, "quantity") or s["left"]          # the end of a contract can come without a number: all of it
        take = min(whole, s["left"])
        s["left"] -= take
        old = {**part(t, take, whole), "symbol": s["from"], "quantity": str(take / s["n"]), "multiplier": s["size"]}
        if t.get("price") not in (None, ""):
            old["price"] = str(float(t["price"]) * s["worth"])
        add(old, s["at"])
        if whole - take > 1e-9:
            add(part(t, whole - take, whole), before)

    for t in sorted((t for t in transactions if id(t) not in used), key=lambda x: x.get("executed-at") or ""):
        add(t)
    return out


def _pick_cluster(trade: dict, old: dict) -> Optional[int]:
    """Which close of the trade an existing close record is about: the same moment, else the same
    day, else (records from before partial closes had their own) the last one."""
    clusters = trade.get("close_clusters") or []
    if not clusters:
        return None
    at, day = old.get("cluster_close_at"), old.get("close_date")
    for i, c in enumerate(clusters):
        if at and (c.get("executed_at") or "") == at:
            return i
    for i, c in enumerate(clusters):
        if day and trading_day(c.get("executed_at") or "") == day:
            return i
    return len(clusters) - 1


def _place(old_rows: list[dict], side: str, slot_of, build) -> tuple[dict, list[dict], int]:
    """Give every existing record its place among the rebuilt trades.

    Returns {place: record}, the records without a place that hold something the user wrote, and how
    many moved. Those without a place are kept aside (see PARKED_PATH): merging two orders, or a
    download that came back incomplete, must not delete what was written."""
    placed: dict = {}
    source: dict = {}
    aside: list[dict] = []
    moved = 0
    for old in old_rows:
        slot = slot_of(old)
        if slot is None:
            aside.append(old)
            continue
        if slot in placed:
            # two records for one trade: the one with something in it stays
            loser = old
            if _has_writing(old, side) and not _has_writing(source[slot], side):
                loser, source[slot], placed[slot] = source[slot], old, build(slot, old)
            aside.append(loser)
            continue
        placed[slot], source[slot] = build(slot, old), old
        moved += slot[0] != old.get("trade_id")
    return placed, [r for r in aside if _has_writing(r, side)], moved


def _add_greeks(entries, side: str) -> None:
    """Greeks, IV and POP for records that have none yet. Best effort: an old contract may have no
    price left, and the page offers to fill them in by hand."""
    import journal_greeks as _jg
    for entry in entries:
        if entry.get(f"delta_at_{side}") is None:
            r = _jg.compute_entry_greeks(entry, side=side)
            if "error" not in r:
                entry.update({k: v for k, v in r.items() if not k.startswith("_")})


def _keep_later_edits(rebuilt: list[dict], before: list[dict], now: list[dict], fields: tuple) -> None:
    """The user may save while the sync works out Greeks, which can take a minute: what changed in the
    file since the sync read it goes into the rebuilt records."""
    was, new = {e.get("id"): e for e in before}, {e.get("id"): e for e in rebuilt}
    for e in now:
        target, old = new.get(e.get("id")), was.get(e.get("id"))
        if target is None or old is None or e == old:
            continue
        for k in fields:
            if e.get(k) != old.get(k):
                target[k] = e.get(k)


def sync_entries_from_trades_raw(report_fn=None) -> dict:
    """Group transactions into spread-level trades and make sure each has an open record, and one
    close record per close. What the user wrote is carried over, also when a trade changes its id."""
    with _sync_lock:
        restored = restore_screenshots()      # before the sync reads the records
        if restored and report_fn:
            report_fn(f"[journal] sync: {restored} screenshots found on the disk are back in their records")
        return {**_sync(report_fn), "screenshots_restored": restored}


def _sync(report_fn=None) -> dict:
    if not TRADES_RAW_PATH.exists():
        if report_fn: report_fn("trades_raw.json missing — run fetch_trades.py first")
        return {"open_added": 0, "close_added": 0, "total_trades": 0, "error": "no trades_raw"}
    raw = json.loads(TRADES_RAW_PATH.read_text(encoding="utf-8"))
    txs = raw.get("transactions", [])
    if not txs:
        return {"open_added": 0, "close_added": 0, "total_trades": 0}

    txs = _apply_forward_splits(txs)
    txs = _apply_open_merges(txs)          # 作者合并的同票同天单 → 聚成一单
    trades = group_trades(txs)
    by_id = {t["trade_id"]: t for t in trades}
    by_open_at: dict[str, list[dict]] = defaultdict(list)
    for t in trades:
        if t.get("open_at"):
            by_open_at[t["open_at"]].append(t)

    with _save_lock:
        old_opens, old_closes, parked = load_open_entries(), load_close_entries(), _load_jsonl(PARKED_PATH)

    # A place is (trade_id,) for an open record and (trade_id, time of the close) for a close record.
    def open_slot(old):
        tid = _migrate_legacy_open(old, by_id, by_open_at)
        return (tid,) if tid else None

    def close_slot(old):
        tid = _migrate_legacy_open(old, by_id, by_open_at)
        i = _pick_cluster(by_id[tid], old) if tid else None
        return None if i is None else (tid, by_id[tid]["close_clusters"][i].get("executed_at") or "")

    side_of = lambda e: "close" if str(e.get("id", "")).startswith("close-") else "open"
    opens, aside_o, moved_o = _place(old_opens + [e for e in parked if side_of(e) == "open"], "open", open_slot,
                                     lambda slot, old: _build_migrated_open(by_id[slot[0]], old))
    open_added = 0
    for t in trades:
        if (t["trade_id"],) not in opens:
            opens[(t["trade_id"],)] = _new_open_entry(t)
            open_added += 1

    def cluster_index(slot):
        return next(i for i, c in enumerate(by_id[slot[0]]["close_clusters"]) if (c.get("executed_at") or "") == slot[1])

    closes, aside_c, moved_c = _place(
        old_closes + [e for e in parked if side_of(e) == "close"], "close", close_slot,
        lambda slot, old: _build_migrated_close(by_id[slot[0]], old, opens[(slot[0],)]["id"], cluster_index(slot)))
    close_added = 0
    for t in trades:
        for i, c in enumerate(t.get("close_clusters") or []):
            slot = (t["trade_id"], c.get("executed_at") or "")
            if slot not in closes:
                closes[slot] = _new_close_entry(t, opens[(t["trade_id"],)]["id"], i)
                close_added += 1

    new_opens, new_closes, aside = list(opens.values()), list(closes.values()), aside_o + aside_c
    for c in new_closes:
        _position_greeks(opens.get((c["trade_id"],)), c)
    try:
        _add_greeks(new_opens, "open")
        _add_greeks(new_closes, "close")
    except Exception as e:
        if report_fn:
            report_fn(f"[journal] sync: greeks compute skipped — {e}")

    with _save_lock:
        _keep_later_edits(new_opens + aside_o, old_opens, load_open_entries(), _OPEN_USER_FIELDS)
        _keep_later_edits(new_closes + aside_c, old_closes, load_close_entries(), _CLOSE_USER_FIELDS)
        # A record without a place and without a word is dropped, unless its first word came during the sync.
        known = {e.get("id") for e in new_opens + new_closes + aside}
        aside += [e for side, rows in (("open", load_open_entries()), ("close", load_close_entries()))
                  for e in rows if e.get("id") not in known and _has_writing(e, side)]
        if aside or parked:
            _rewrite_jsonl(PARKED_PATH, aside)     # first: a crash in between leaves a copy too many, not one too few
        _rewrite_jsonl(OPEN_PATH, new_opens)
        _rewrite_jsonl(CLOSE_PATH, new_closes)

    was_parked = {e.get("id") for e in parked}
    put_aside = sum(1 for e in aside if e.get("id") not in was_parked)
    pending_open = sum(1 for e in new_opens if e.get("status") == "pending")
    pending_close = sum(1 for e in new_closes if e.get("status") == "pending")
    if report_fn:
        report_fn(f"[journal] sync: {open_added} new open, {close_added} new close, "
                   f"{len(trades)} spread-trades total (moved {moved_o}+{moved_c}, {put_aside} put aside)")
    return {
        "open_added": open_added,
        "close_added": close_added,
        "migrated_open": moved_o,
        "migrated_close": moved_c,
        "put_aside": put_aside,        # records with text whose trade is not there now; they come back with it
        "total_trades": len(trades),
        "pending_open": pending_open,
        "pending_close": pending_close,
        "damaged": damaged_lines(),       # lines of the record files that cannot be read; they stay in the file
    }


def _position_greeks(open_entry: Optional[dict], close_entry: dict) -> None:
    """Greeks at the close used to be worked out for the closing order, so a long call ended with a
    negative delta. One and two legs never change the sign of their delta while they are held:
    where entry and exit disagree, the numbers are turned round, and the chance of profit with them."""
    a, b = (open_entry or {}).get("delta_at_open"), close_entry.get("delta_at_close")
    simple = (close_entry.get("strategy") or "").startswith(("Long ", "Short ", "Vertical"))
    if simple and isinstance(a, (int, float)) and isinstance(b, (int, float)) and a * b < 0:
        for k in ("delta_at_close", "gamma_at_close", "theta_at_close", "vega_at_close"):
            if isinstance(close_entry.get(k), (int, float)):
                close_entry[k] = -close_entry[k]
        if isinstance(close_entry.get("pop_at_close"), (int, float)):
            close_entry["pop_at_close"] = round(100 - close_entry["pop_at_close"], 1)


def _carry_over(fresh: dict, old: dict, fields: tuple, side: str, same_legs: bool, same_size: bool) -> dict:
    """What was filled in by hand or worked out once moves to the rebuilt record. Price and Greeks
    belong to a certain set of contracts: after a merge, or when the order filled further, they
    would describe another trade."""
    for k in fields:
        if old.get(k) in (None, "", [], {}):
            continue
        if k == f"{side}_price" and not (same_legs and same_size):
            continue
        if k.endswith(f"_at_{side}") and not same_legs:
            continue
        fresh[k] = old[k]
    # A field this code does not know, written by a newer version or another tool, is not ours to drop.
    # The screenshots were lost that way: saved into the record, missing in the list of what to carry over.
    fresh.update({k: v for k, v in old.items() if k not in fresh and k not in fields})
    fresh["id"] = old.get("id", fresh["id"])   # preserve URL stability
    fresh["created_at"] = old.get("created_at", fresh["created_at"])
    return fresh


def _symbols(legs) -> set:
    return {(l.get("symbol") or "").strip() for l in legs or []}


def _build_migrated_open(trade: dict, legacy_entry: dict) -> dict:
    """Rebuild an open record from the fills, with everything the user filled in."""
    fresh = _new_open_entry(trade)
    return _carry_over(fresh, legacy_entry, _OPEN_USER_FIELDS, "open",
                       _symbols(fresh["legs"]) == _symbols(legacy_entry.get("legs")),
                       fresh["quantity"] == legacy_entry.get("quantity"))


def _build_migrated_close(trade: dict, legacy_entry: dict, open_id: str,
                          cluster_idx: int = -1) -> dict:
    fresh = _new_close_entry(trade, open_id, cluster_idx)
    return _carry_over(fresh, legacy_entry, _CLOSE_USER_FIELDS, "close",
                       _symbols(fresh["close_legs"]) == _symbols(legacy_entry.get("close_legs")),
                       fresh["quantity"] == legacy_entry.get("quantity"))


# ── Economics backfill ────────────────────────────────────────────────────

ECON_FIELDS = ("max_profit", "max_loss", "spread_width", "net_premium",
               "is_credit", "dte_at_open")


def _econ_for_pair(open_entry: dict) -> dict:
    """Compute economics block from an open entry's legs."""
    legs = open_entry.get("legs") or []
    e = _te.spread_economics(legs)
    return {
        "max_profit": e["max_profit"],
        "max_loss": e["max_loss"],
        "spread_width": e["spread_width"],
        "net_premium": e["net_premium"],
        "is_credit": e["is_credit"],
        "dte_at_open": _te.dte_at_open(legs, open_entry.get("open_date") or ""),
        "econ_note": e["note"],
    }


@_locked
def backfill_economics(report_fn=None) -> int:
    """Idempotently add the economics block to close entries lacking it.

    Joins close entries to their matching open entry by open_entry_id
    (falling back to trade_id). Returns the count of entries updated.
    """
    opens = load_open_entries()
    closes = load_close_entries()
    by_id = {o.get("id"): o for o in opens}
    by_tid = {o.get("trade_id"): o for o in opens}
    changed = 0
    for c in closes:
        if "econ_note" in c:           # idempotency marker
            continue
        o = by_id.get(c.get("open_entry_id")) or by_tid.get(c.get("trade_id"))
        if not o:
            continue
        c.update(_econ_for_pair(o))
        changed += 1
    if changed:
        _rewrite_jsonl(CLOSE_PATH, closes)
        if report_fn:
            report_fn(f"backfilled economics on {changed} entries")
    return changed


# ── Aggregate / list helpers (for API + stats) ────────────────────────────

def list_entries(status: str = "all", kind: str = "all") -> list[dict]:
    """Return entries optionally filtered. kind: 'open'/'close'/'all'."""
    out = []
    if kind in ("open", "all"):
        out.extend({**e, "_kind": "open"} for e in load_open_entries())
    if kind in ("close", "all"):
        out.extend({**e, "_kind": "close"} for e in load_close_entries())
    if status != "all":
        out = [e for e in out if e.get("status") == status]
    out.sort(key=lambda e: e.get("created_at", ""), reverse=True)
    return out


def get_entry(entry_id: str) -> Optional[dict]:
    for e in load_open_entries():
        if e.get("id") == entry_id:
            return {**e, "_kind": "open"}
    for e in load_close_entries():
        if e.get("id") == entry_id:
            return {**e, "_kind": "close"}
    return None


def get_paired_entries(trade_id: str) -> dict:
    """Both sides of a trade. It can have several closes: `closes` has them all, `close` the last."""
    open_e = next((e for e in load_open_entries() if e.get("trade_id") == trade_id), None)
    closes = sorted((e for e in load_close_entries() if e.get("trade_id") == trade_id),
                    key=lambda e: e.get("cluster_close_at") or e.get("close_date") or "")
    return {"open": open_e, "close": closes[-1] if closes else None, "closes": closes}


# ── CLI ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--sync", action="store_true",
                    help="Sync entries from trades_raw.json (backfill all)")
    args = ap.parse_args()
    if args.sync:
        result = sync_entries_from_trades_raw(report_fn=print)
        print(json.dumps(result, indent=2))
    else:
        # Default: print summary
        opens = load_open_entries()
        closes = load_close_entries()
        print(f"Open entries: {len(opens)} ({sum(1 for e in opens if e.get('status')=='pending')} pending)")
        print(f"Close entries: {len(closes)} ({sum(1 for e in closes if e.get('status')=='pending')} pending)")
