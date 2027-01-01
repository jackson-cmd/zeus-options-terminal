"""The separate AI for news: summaries and translation go to it, everything else does not, and when it
fails the main AI (or Google and Bing for headlines) takes over."""
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import zeus_ai
import zeus_config as hc

ROOT = Path(__file__).resolve().parents[1]


class Fake:
    """An OpenAI-compatible service on this computer that keeps what it was asked."""

    def __init__(self, name):
        self.asked, self.status, self.name, self.finish = [], 200, name, "stop"
        fake = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                fake.asked.append((self.path, self.headers.get("authorization"), body))
                user = body["messages"][1]["content"]
                text = fake.name
                if "Simplified Chinese" in body["messages"][0]["content"]:
                    text = "```json\n" + json.dumps({k: "译文：" + v for k, v in json.loads(user).items()}) + "\n```"
                out = json.dumps({"choices": [{"message": {"content": text}, "finish_reason": fake.finish}],
                                  "usage": {"prompt_tokens": 5, "completion_tokens": 2}}).encode()
                if fake.status >= 400:
                    out = f"bad key {self.headers.get('authorization')}".encode()      # some services repeat it
                self.send_response(fake.status)
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass
        self.http = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.http.server_port}/openai"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def services(monkeypatch):
    main, news = Fake("main"), Fake("news")
    for k, v in {"ai_provider": "openai", "openai_base_url": main.url, "openai_api_key": "k-main",
                 "ai_model_fast": "main-model", "news_ai_base_url": news.url, "news_ai_key": "k-news",
                 "news_ai_model": "news-model", "language": "zh"}.items():
        monkeypatch.setenv("ZEUS_" + k.upper(), v)
    zeus_ai._news_state.update(down_until=0.0, error="")
    yield main, news
    zeus_ai._news_state.update(down_until=0.0, error="")
    for s in (main, news):
        s.http.shutdown()
        s.http.server_close()


def test_only_news_goes_to_the_news_ai(services):
    main, news = services
    text, usage, err = zeus_ai.complete("s", "u", task="news")
    assert (text, usage["model"], err) == ("news", "news-model", None)
    path, auth, body = news.asked[0]
    assert (path, auth, body["model"]) == ("/openai/chat/completions", "Bearer k-news", "news-model")
    text, usage, err = zeus_ai.complete("s", "u")
    assert (text, usage["model"], err) == ("main", "main-model", None) and len(news.asked) == 1


@pytest.mark.parametrize("status,finish", [(500, "stop"), (429, "stop"), (200, "length")])
def test_the_main_ai_takes_over(services, status, finish):
    main, news = services
    news.status, news.finish = status, finish
    text, usage, err = zeus_ai.complete("s", "u", task="news")
    assert (text, usage["model"], err) == ("main", "main-model", None)
    zeus_ai.complete("s", "u", task="news")
    # a service that is down is left alone for five minutes; one answer that was too long is not its fault
    assert len(news.asked) == (1 if status >= 400 else 2) and zeus_ai.news_status()["error"]


def test_without_a_news_ai_nothing_changes(services, monkeypatch):
    main, news = services
    monkeypatch.setenv("ZEUS_NEWS_AI_MODEL", "")
    assert not zeus_ai.news_ready() and zeus_ai.complete("s", "u", task="news")[0] == "main" and news.asked == []
    assert zeus_ai.translate(["Apple rises"]) == [None]


def test_the_news_ai_alone_is_enough_for_news(services, monkeypatch):
    monkeypatch.setenv("ZEUS_AI_PROVIDER", "off")
    assert zeus_ai.available("news") and not zeus_ai.available()
    assert zeus_ai.complete("s", "u", task="news")[0] == "news" and zeus_ai.complete("s", "u")[2]


def test_translation_keeps_the_order_and_goes_in_batches(services):
    _, news = services
    texts = [f"Headline number {i} about Apple" for i in range(70)]
    texts[3] = ""
    got = zeus_ai.translate(texts)
    assert got[3] is None and all(z == "译文：" + t for z, t in zip(got, texts) if t) and len(news.asked) == 3


def test_headlines_ask_the_news_ai_first_and_fall_back(services, monkeypatch):
    from benzinga_mcp import digest
    _, news = services
    others = []
    monkeypatch.setattr(digest, "_tr_dispatch", lambda prov, t: others.append(prov) or ["谷歌的译文" for _ in t])
    text = ["Apple raises its full-year guidance"]
    assert digest.translate_lines(text) == ["译文：" + text[0]] and others == []
    monkeypatch.setattr(zeus_ai, "translate", lambda t: ["苹果上调全年指引"])
    others.clear()
    assert digest.translate_lines(text) == ["苹果上调全年指引"] and others == []
    assert digest.translate_status()["current"] == "news-model"
    monkeypatch.setattr(zeus_ai, "translate", lambda t: [None])
    assert digest.translate_lines(text) == ["谷歌的译文"]
    monkeypatch.setenv("ZEUS_NEWS_TRANSLATE", "google")                       # the user's own choice wins
    monkeypatch.setattr(zeus_ai, "translate", lambda t: pytest.fail("asked the AI"))
    assert digest.translate_lines(text) == ["谷歌的译文"]


def test_the_command_line_bridge_passes_the_task_on(services):
    main, news = services
    def run(**env):
        p = subprocess.run([sys.executable, str(ROOT / "zeus/zeus_ai_cli.py"), "-p", "--model", "haiku",
                            "--output-format", "json", "--system-prompt", "s"], input="u", text=True,
                           capture_output=True, env={**os.environ, **env})
        return json.loads(p.stdout)
    d = run(ZEUS_AI_TASK="news")
    assert (d["result"], d["model"]) == ("news", "news-model")
    assert run()["result"] == "main"
    news.status = 500                                    # the reason goes to stderr, stdout stays JSON
    assert run(ZEUS_AI_TASK="news")["result"] == "main"


def test_the_key_is_never_sent_to_the_page(services):
    s = hc.public_view()["settings"]["news_ai_key"]
    assert s["is_set"] and "value" not in s and "k-news" not in json.dumps(hc.public_view())


def test_a_key_repeated_in_an_error_is_not_passed_on(services, capfd):
    main, news = services
    main.status = news.status = 401
    _, _, err = zeus_ai.complete("s", "u", task="news")
    assert "401: bad key Bearer ***" in err and "k-main" not in err
    assert "401: bad key Bearer ***" in zeus_ai.news_status()["error"]
    out = capfd.readouterr()
    assert "k-news" not in out.err + out.out + zeus_ai.news_status()["error"]
