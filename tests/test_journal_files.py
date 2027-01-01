"""The files with what you wrote: a line that cannot be read must outlive every later save."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent / "zeus"
sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "trade_journal")) if p not in sys.path]

# cut off, cut in the middle of a Chinese character, no record, no week
DAMAGED = [b'{"week": "2026-W11", "content": "eleven', '{"week": "2026-W12", "content": "跌'.encode()[:-1], b"null", b'{"content": "a week without its name"}']


def test_a_damaged_weekly_review_survives_every_save(tmp_path, monkeypatch):
    import weekly_reviews as wr
    monkeypatch.setattr(wr, "STORE_PATH", tmp_path / "weekly_reviews.jsonl")
    wr.upsert({"week": "2026-W10", "content": "ten"})
    with wr.STORE_PATH.open("ab") as f:
        f.write(b"\n".join(DAMAGED) + b"\n")
    wr.upsert({"week": "2026-W13", "content": "十三"})
    wr.upsert({"week": "2026-W10", "content": "ten again"})
    assert wr.delete("2026-W13")
    assert [(r["week"], r["content"]) for r in wr.read_all()] == [("2026-W10", "ten again")]
    assert [s["week"] for s in wr.list_summary()] == ["2026-W10"]
    assert wr.damaged_lines() == len(DAMAGED)
    assert wr.STORE_PATH.read_bytes().splitlines()[1:] == DAMAGED, "byte for byte, and once each"


def test_a_damaged_record_survives_every_save(tmp_path, monkeypatch):
    je = pytest.importorskip("journal_entries")
    for name in ("OPEN_PATH", "CLOSE_PATH", "PARKED_PATH"):
        monkeypatch.setattr(je, name, tmp_path / (name.lower() + ".jsonl"))
    je.upsert_open_entry({"id": "a", "trade_id": "a"})
    lost = json.dumps({"id": "b", "trade_id": "b", "one_line_thesis": "why I bought"}).encode()[:-5]
    with je.OPEN_PATH.open("ab") as f:
        f.write(lost + b"\n" + DAMAGED[1] + b"\n")
    je.upsert_open_entry({"id": "c", "trade_id": "c"})
    assert je.update_entry_fields("a", {"one_line_thesis": "x"})
    assert [r["id"] for r in je.load_open_entries()] == ["a", "c"]
    assert je.damaged_lines() == 2
    assert je.OPEN_PATH.read_bytes().splitlines()[2:] == [lost, DAMAGED[1]]


def test_every_reader_of_the_records_steps_over_a_damaged_line(tmp_path, monkeypatch):
    # the line stays in the file now, so one reader that stops at it would stay broken: /journal-review did
    import ai_review
    from journal_expiry_whatif.engine import _rows
    from journal_review import engine
    path = tmp_path / "entries_close.jsonl"
    path.write_bytes(b'{"id": "a"}\n' + b"\n".join(DAMAGED[:3]) + b'\n\n{"id": "b"}\n')
    monkeypatch.setattr(ai_review, "DATA", tmp_path)
    for rows in (engine._load_jsonl(path), _rows(path), ai_review._load("entries_close.jsonl")):
        assert [r["id"] for r in rows] == ["a", "b"]


def test_no_other_module_reads_the_records_on_its_own():
    known = {"journal_entries.py", "ai_review.py", "engine.py", "kpi.py", "__init__.py", "optionstrat_server.py"}
    found = {p.name for p in ROOT.rglob("*.py") if re.search(r"entries_(open|close)\.jsonl", p.read_text(encoding="utf-8"))}
    assert found <= known, "a new reader of the record files has to step over damaged lines too; then add it here"
