"""YouTube earnings-call transcript for the SEC pane's 📞 button.

SEC and Benzinga don't host earnings-call transcripts (Benzinga only has the
conference-call *schedule*). We pull them from YouTube via the yt-dlp CLI:
search "{ticker} earnings call", pick the longest recent match, download the
English auto-captions (json3), clean them into paragraphs, and render an HTML
page that loads in the same #secFrame iframe — so the existing bilingual
translator walks it unchanged. Cached per ticker on disk.

Caveats: YouTube auto-captions have recognition errors and aren't official; not
every company/quarter has a call on YouTube. yt-dlp solves YouTube's JS
challenges via deno (must be on PATH).

With an Equibles API key saved (Settings → Other data), the latest call comes from
Equibles first, turn by turn with each speaker's name and role, and YouTube stays the
fallback whenever Equibles has nothing (zeus_equibles returns None quietly).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

_CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "sec_tr_cache" / "transcripts"
_FRESH_SECS = 2 * 86400          # re-search if cache older than 2 days (picks up new quarters)


class NoAnswer(Exception):
    """YouTube could not be reached or refused. `video` is the call's title when the search still worked."""

    def __init__(self, why: str, video: str = ""):
        super().__init__(why)
        self.video = video


class NeedsYtDlp(Exception):
    """yt-dlp is not on this computer, or too old for YouTube as it is now: asking again changes nothing."""

    def __init__(self, old: bool = False):
        super().__init__("yt-dlp is out of date" if old else "yt-dlp is not installed")
        self.old = old


def _run(args: list, timeout: int) -> tuple[str, str]:
    """yt-dlp's output and why it failed. It exits with 0 when YouTube answered and had nothing."""
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "", f"no answer within {timeout} s"
    why = (p.stderr or "").strip().splitlines()
    return p.stdout or "", (why[-1] if why else f"yt-dlp exit {p.returncode}") if p.returncode else ""


def _yt_dlp() -> str:
    # started from the Dock or as a service, ZEUS has a short PATH: also look where brew and pipx put it
    for c in (shutil.which("yt-dlp"), "/opt/homebrew/bin/yt-dlp", "/usr/local/bin/yt-dlp",
              shutil.which("yt-dlp", path=str(Path.home() / ".local" / "bin"))):
        if c and os.path.exists(c):
            return c
    raise NeedsYtDlp()


def _failed(why: str) -> Exception:
    # yt-dlp asks for its latest version when it cannot read YouTube's answer, never for a network error
    return NeedsYtDlp(old=True) if "latest version" in why else NoAnswer(why)


def _esc(s) -> str:
    return (str(s if s is not None else "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


# ─── search + pick the best earnings-call video ──────────────────────────────

def _search(ticker: str, yt: str) -> list:
    q = f"ytsearch6:{ticker} earnings call"
    out, failed = _run(
        [yt, q, "--skip-download", "--no-warnings", "--no-playlist",
         "--print", "%(id)s\t%(title)s\t%(duration)s\t%(upload_date)s"], 90)
    cands = []
    for line in out.splitlines():
        p = line.split("\t")
        if len(p) < 4 or not p[0]:
            continue
        try:
            dur = int(float(p[2]))
        except Exception:
            dur = 0
        cands.append({"id": p[0], "title": p[1], "dur": dur, "up": p[3]})
    if failed and not cands:            # one private video among the six fails too: the others will do
        raise _failed(failed)
    return cands


def _pick(cands: list, ticker: str):
    tl = ticker.lower()

    def score(c):
        t = (c["title"] or "").lower()
        s = 0
        if "earnings" in t:
            s += 3
        if "call" in t or "conference" in t:
            s += 2
        if tl in t.split() or ("$" + tl) in t:
            s += 2
        if 1200 <= c["dur"] <= 7800:            # full call ≈ 20–130 min
            s += 3
        elif c["dur"] < 600:                    # clip / news segment
            s -= 3
        return (s, c.get("up", ""))             # tie-break: newer upload

    pool = [c for c in cands if c["dur"] >= 900] or cands
    return max(pool, key=score) if pool else None


# ─── caption download + clean ────────────────────────────────────────────────

def _evtext(ev: dict) -> str:
    b = ""
    for sg in ev.get("segs") or []:
        u = sg.get("utf8", "")
        if not u:
            continue
        # captions drop the space at line wraps → re-insert when a word would glue
        if b and not b[-1].isspace() and u[0] not in " \n.,!?;:)'\"]%":
            b += " "
        b += u
    return b


def _paragraphs(events: list) -> list:
    paras, cur, last_t = [], "", None
    for ev in events:
        if not ev.get("segs"):
            continue
        t = ev.get("tStartMs", 0)
        tx = _evtext(ev)
        if not tx.strip():
            continue
        if last_t is not None and ((t - last_t > 1400 and len(cur) > 180) or len(cur) > 360):
            paras.append(cur.strip())
            cur = ""
        if cur and not cur[-1].isspace():
            cur += " "
        cur += tx
        last_t = t
    if cur.strip():
        paras.append(cur.strip())
    return [re.sub(r"\s+", " ", p).strip() for p in paras if len(p.strip()) > 2]


def _fetch_captions(vid: str, yt: str) -> list:
    with tempfile.TemporaryDirectory() as td:
        _, failed = _run(
            [yt, f"https://www.youtube.com/watch?v={vid}", "--skip-download",
             "--write-subs", "--write-auto-subs", "--sub-langs", "en.*",
             "--sub-format", "json3", "--no-warnings", "-o", os.path.join(td, "%(id)s")], 150)
        files = [f for f in os.listdir(td) if f.endswith(".json3")]
        if not files:
            if failed:
                raise _failed(failed)
            return []
        # prefer plain "en" over "en-orig"/translations when present
        files.sort(key=lambda f: (".en." not in f, f))
        data = json.loads(Path(os.path.join(td, files[0])).read_text("utf-8"))
    return _paragraphs(data.get("events", []))


# ─── render ──────────────────────────────────────────────────────────────────

def _render(ticker: str, pick: dict, paras: list) -> str:
    src = f"https://www.youtube.com/watch?v={pick['id']}"
    up = pick.get("up", "") or ""
    date = f"{up[:4]}-{up[4:6]}-{up[6:8]}" if len(up) == 8 else ""
    body = "\n".join(f'<div class="tr-p">{_esc(p)}</div>' for p in paras)
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f'<title>{_esc(ticker)} earnings call</title>'
        '<style>body{font-family:-apple-system,system-ui,sans-serif;max-width:820px;'
        'margin:0 auto;padding:22px 28px;color:#1a1a1a;line-height:1.65;background:#fff}'
        'h1{font-size:19px;margin:0 0 4px}.meta{color:#666;font-size:13px;margin-bottom:18px}'
        '.meta a{color:#1a73e8}.tr-p{margin:11px 0;font-size:15px}'
        '.note{color:#999;font-size:12px;margin-top:26px;border-top:1px solid #eee;padding-top:10px}</style>'
        '</head><body>'
        f'<h1>{_esc(ticker)} · 财报电话会 Earnings call</h1>'
        f'<div class="meta">{_esc(pick.get("title"))} · {_esc(date)} · 来源 Source '
        f'<a href="{src}" target="_blank" rel="noopener">YouTube ↗</a> · 自动字幕 automatic captions</div>'
        f'{body}'
        '<div class="note">字幕由 YouTube 自动生成，可能有识别误差，非官方记录。'
        'SEC / Benzinga 不提供电话会文字记录。<br>'
        'YouTube wrote these captions automatically: they may contain mistakes and are not an official record.</div>'
        '</body></html>')


def _render_equibles(tr: dict) -> str:
    """Same page shell as _render, one block per turn with the speaker above the words."""
    def who(t):
        name, role = t.get("speakerName"), t.get("speakerRole")
        if name and role:
            return f"{name} · {role}"
        idx = t.get("speakerIndex")
        return name or role or (f"Speaker {idx}" if idx is not None else "Speaker")

    turns = tr.get("turns") or []
    labelled = tr.get("hasSpeakerLabels", True)
    body = "\n".join(
        (f'<div class="tr-sp">{_esc(who(t))}</div>' if labelled else "")
        + f'<div class="tr-p">{_esc(t.get("text"))}</div>' for t in turns)
    date = str(tr.get("callDate") or "")[:10]
    note = ('这是公司提交的电话会摘要，不是逐字稿。' if tr.get("isFiledRecord")
            else '文字稿来自 Equibles，每段标出发言人和职务。')
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f'<title>{_esc(tr.get("ticker"))} earnings call</title>'
        '<style>body{font-family:-apple-system,system-ui,sans-serif;max-width:820px;'
        'margin:0 auto;padding:22px 28px;color:#1a1a1a;line-height:1.65;background:#fff}'
        'h1{font-size:19px;margin:0 0 4px}.meta{color:#666;font-size:13px;margin-bottom:18px}'
        '.tr-sp{margin:18px 0 2px;font-size:13px;font-weight:600;color:#1a73e8}.tr-p{margin:2px 0 11px;font-size:15px}'
        '.note{color:#999;font-size:12px;margin-top:26px;border-top:1px solid #eee;padding-top:10px}</style>'
        '</head><body>'
        f'<h1>{_esc(tr.get("ticker"))} · 财报电话会 transcript</h1>'
        f'<div class="meta">{_esc(tr.get("title"))} · {_esc(date)} · 来源 Equibles</div>'
        f'{body}'
        f'<div class="note">{note}</div>'
        '</body></html>')


def _from_equibles(ticker: str, refresh: bool) -> str | None:
    try:
        import zeus_equibles
        tr = zeus_equibles.latest_transcript(ticker, refresh=refresh)
    except Exception:
        return None
    return _render_equibles(tr) if tr and tr.get("turns") else None


def _err(ticker: str, msg: str) -> str:
    return (
        '<!doctype html><html><head><meta charset="utf-8"></head>'
        '<body data-empty="1" style="font-family:system-ui;padding:40px;color:#333;background:#fff">'
        f'<h2>{_esc(ticker)} · 电话会 transcript</h2>'
        f'<p style="color:#a00">{_esc(msg)}</p>'
        '<p style="color:#888;font-size:13px">SEC / Benzinga 不提供电话会文字记录；本功能从 '
        'YouTube 抓取，不是每家公司每季都有，或视频暂无英文字幕。</p>'
        '<p style="color:#888;font-size:13px">The SEC and Benzinga publish no call transcripts. This page reads '
        'YouTube captions, and not every call is there with English ones.</p></body></html>')


def no_answer_html(ticker: str, e: NoAnswer) -> str:
    """The page for NoAnswer. "No video found" would be a claim nobody checked."""
    ticker, why = ticker.upper(), str(e)
    refused = re.search(r"HTTP Error 4\d\d|Sign in to confirm", why)      # a 429 passes in minutes
    zh = "YouTube 这次拒绝了请求" if refused else "这次没连上 YouTube"
    en = "YouTube refused the request this time" if refused else "YouTube could not be reached this time"
    if e.video:
        zh, en = f"找到了视频《{e.video}》，没取到字幕：{zh}。", f"The video was found, but {en}, so there are no captions to show."
    else:
        zh, en = f"{zh}，还不知道有没有这场电话会。", f"{en}, so it is not known whether there is a call."
    zh += "过几分钟再试。" if refused else "可以再试一次。"
    en += " Try again in a few minutes." if refused else " You can try again."
    return (
        '<!doctype html><html><head><meta charset="utf-8"></head>'
        '<body data-empty="again" style="font-family:system-ui;padding:40px;color:#333;background:#fff">'
        f'<h2>{_esc(ticker)} · 电话会 transcript</h2>'
        f'<p style="color:#a00">{_esc(zh)}<br>{_esc(en)}</p>'
        f'<p><a id="again" href="/api/sec/transcript?ticker={quote(ticker, safe="")}" style="color:#1a73e8">再试一次 · Try again</a></p>'
        f'<p style="color:#888;font-size:13px;overflow-wrap:anywhere">{_esc(why[:300])}</p></body></html>')


def _install(old: bool) -> str:
    """The command for the computer ZEUS runs on. The Docker image has neither brew nor pipx: no command."""
    import zeus_config
    if zeus_config.in_container():
        return ""
    return f"{'brew' if sys.platform == 'darwin' else 'pipx'} {'upgrade' if old else 'install'} yt-dlp"


def needs_yt_dlp_html(ticker: str, e: NeedsYtDlp) -> str:
    """The page for NeedsYtDlp: what is missing and how to get it. No "try again": it would not help."""
    command = _install(e.old)
    if e.old:
        zh = "读不了电话会：yt-dlp 看不懂 YouTube 现在的回答，多半是版本太旧。"
        en = "Calls cannot be read: yt-dlp does not understand what YouTube answers now. It is probably out of date."
    else:
        zh = "读不了电话会：运行 ZEUS 的这台电脑没装 yt-dlp。ZEUS 用这个可选的程序读 YouTube 的字幕。" if command else \
             "读不了电话会：ZEUS 的 Docker 镜像里没有 yt-dlp，它用来读 YouTube 的字幕。"
        en = "Calls cannot be read: yt-dlp is not installed on the computer that runs ZEUS. It reads YouTube's captions with this optional program." if command else \
             "Calls cannot be read: ZEUS's Docker image comes without yt-dlp, the program that reads YouTube's captions."
    how = "" if not command else (
        f'<p>{"更新" if e.old else "安装"}：在这台电脑的终端运行下面这条命令，完成后再打开电话会。<br>'
        f'To {"update" if e.old else "install"} it, run this command in a terminal on that computer, then open the call again.</p>'
        f'<p><code style="padding:6px 10px;border:1px solid #ddd;border-radius:4px;background:#f6f6f6;font-size:14px">{command}</code></p>'
        '<p><a href="https://github.com/yt-dlp/yt-dlp/wiki/Installation" target="_blank" rel="noopener" style="color:#1a73e8">其他装法 · Other ways to install it</a></p>')
    return (
        '<!doctype html><html><head><meta charset="utf-8"></head>'
        '<body data-empty="setup" style="font-family:system-ui;padding:40px;color:#333;background:#fff">'
        f'<h2>{_esc(ticker.upper())} · 电话会 transcript</h2>'
        f'<p style="color:#a00">{zh}<br>{en}</p>{how}'
        '<p style="color:#666;font-size:13px">不用 yt-dlp 也可以：在设置的「其他数据」里填 Equibles API key。<br>'
        'Or do without yt-dlp: save an Equibles API key in Settings, Other data.</p></body></html>')


def get_transcript_html(ticker: str, refresh: bool = False) -> str:
    ticker = ticker.upper()
    html = _from_equibles(ticker, refresh)
    if html:
        return html
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = _CACHE_DIR / f"{re.sub(r'[^A-Z0-9._-]', '', ticker) or '_'}.html"
    if cache.exists() and not refresh and (time.time() - cache.stat().st_mtime < _FRESH_SECS):
        return cache.read_text("utf-8")
    yt = _yt_dlp()
    pick = _pick(_search(ticker, yt), ticker)
    if not pick:
        return _err(ticker, "没找到该公司的财报电话会视频 · No video of an earnings call found")
    try:
        paras = _fetch_captions(pick["id"], yt)
    except NoAnswer as e:
        raise NoAnswer(str(e), pick.get("title") or pick["id"]) from e
    if not paras:
        return _err(ticker, f"找到视频《{pick.get('title')}》但没有可用的英文字幕 · The video found has no English captions")
    html = _render(ticker, pick, paras)
    try:
        cache.write_text(html, "utf-8")
    except Exception:
        pass
    return html
