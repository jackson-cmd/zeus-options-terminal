"""Fidelity's two downloads. Every account, holding and amount here is made up."""
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

import local_broker as lb
import zeus_config as hc

HEAD = ("Account number,Account name,Investment type,Symbol,Description,Quantity,Last price,Last price change,Current value,"
        "Today's gain/loss dollar,Today's gain/loss percent,Total gain/loss dollar,Total gain/loss percent,Percent of account,"
        "Cost basis total,Average cost basis,Type\n")
OLD_HEAD = ("Account Number,Account Name,Symbol,Description,Quantity,Last Price,Last Price Change,Current Value,"
            "Today's Gain/Loss Dollar,Today's Gain/Loss Percent,Total Gain/Loss Dollar,Total Gain/Loss Percent,Percent Of Account,"
            "Cost Basis Total,Average Cost Basis,Type\n")
FOOT = '\n"The data and information in this spreadsheet is provided to you solely for your use."\n\n"Date downloaded Mar-09-2026 1:00 p.m ET"\n'


def holding(symbol, qty, total, average, account="X00000001", value="$1.00", last="$1.00"):
    return f'{account},Individual,Stocks,{symbol},MADE UP,{qty},{last},$0.00,{value},$0.00,0%,$0.00,0%,1%,"{total}",{average},Cash,\n'


def cash(amount, symbol="SPAXX**", account="X00000001"):
    return f'{account},Individual,Cash,{symbol},HELD IN MONEY MARKET,,,,"{amount}",,,,,10%,,,Cash,\n'


POSITIONS = (HEAD + holding("AAPL", "10", "$2,000.00", "$200.00") + holding(" -MSFT260417P300", "-2", "$500.68", "$2.50")
             + holding(" -KO260417C70", "3", "$300.00", "$1.00") + cash("$1,500.25")
             + holding("AAPL", "5.5", "$1,210.00", "$220.00", "X00000002") + cash("$100.00", account="X00000002")
             + "X00000002,Individual,,Pending activity,,,,,$-50.25,,,,,,\n" + FOOT)

HISTORY_HEAD = ("\n\nRun Date,Action,Symbol,Description,Type,Price ($),Quantity,Commission ($),Fees ($),Accrued Interest ($),"
                "Amount ($),Cash Balance ($),Settlement Date\n")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(lb, "_ny_today", lambda: date(2026, 3, 10))
    lb.clear_trades()
    hc.update({"manual_starting_cash": ""})
    yield
    lb.clear_trades()
    hc.update({"manual_starting_cash": ""})


def test_positions_become_holdings_and_cash():
    got = lb.import_csv(POSITIONS)
    assert (got["added"], got["errors"], got["as_of"], got["cash"], got["cash_set"]) == (4, [], "2026-03-09", 1550.0, True)
    st = lb.replay()
    held = {k: (p["qty"], round(p["avg"], 4)) for k, p in st["positions"].items()}
    assert held == {"AAPL": (15.5, round(3210 / 15.5, 4)), "MSFT  260417P00300000": (-2, 2.5034),      # not the rounded 2.50
                    "KO    260417C00070000": (3, 1.0)}
    assert st["cash"] == pytest.approx(1550.0, abs=0.01)
    assert {t["date"] for t in lb.load_trades()} == {"2026-03-06T16:00:00"}         # a Monday's file: the Friday before


def test_account_numbers_are_not_stored():
    lb.import_csv(POSITIONS)
    assert "X0000000" not in lb.trades_path().read_text(encoding="utf-8")


def test_the_older_column_names():
    row = "X00000001,Individual,AAPL,MADE UP,10,$1.00,$0.00,$10.00,$0.00,0%,$0.00,0%,1%,$2000.00,$200.00,Cash,\n"
    fund = "X00000001,Individual,FDRXX**,CASH,200.5,$1.00,$0.00,$200.50,n/a,n/a,n/a,n/a,1%,n/a,n/a,Cash\n"
    got = lb.import_csv(OLD_HEAD + row + fund + FOOT)
    assert (got["added"], got["cash"], got["errors"]) == (1, 200.5, [])


def test_a_later_file_takes_the_place_of_the_one_before():
    lb.import_csv(POSITIONS)
    lb.import_csv(POSITIONS)
    assert len(lb.load_trades()) == 4
    got = lb.import_csv(HEAD + holding("AAPL", "7", "$1,400.00", "$200.00") + cash("$900.00") + FOOT.replace("Mar-09", "Mar-10"))
    assert got["cash_set"] and got["others"] == 0
    st = lb.replay()
    assert {k: p["qty"] for k, p in st["positions"].items()} == {"AAPL": 7} and st["cash"] == pytest.approx(900)


def test_trades_of_another_account_stay_and_are_counted():
    lb.add_trades([lb.normalize_trade({"date": "2026-02-02", "symbol": "IBM", "side": "buy", "qty": 1, "price": 100})])
    got = lb.import_csv(POSITIONS)
    assert got["others"] == 1 and "IBM" in lb.replay()["positions"]


def test_a_starting_cash_the_user_typed_stays():
    hc.update({"manual_starting_cash": "12345"})
    got = lb.import_csv(POSITIONS)
    assert not got["cash_set"] and hc.get("manual_starting_cash") == "12345"
    hc.update({"manual_starting_cash": str(got["starting_cash"])})        # the number the message suggests
    assert lb.replay()["cash"] == pytest.approx(1550.0, abs=0.01)
    lb.clear_trades()
    assert hc.get("manual_starting_cash") == str(got["starting_cash"])


def test_clearing_takes_the_cash_back():
    lb.import_csv(POSITIONS)
    lb.clear_trades()
    assert str(hc.get("manual_starting_cash")) in ("", "0")


def test_the_sample_portfolio_makes_room():
    lb.save_trades([{**lb.normalize_trade({"symbol": "NVDA", "side": "buy", "qty": 1, "price": 100}), "id": lb.SAMPLE_PREFIX + "x"}])
    hc.update({"manual_starting_cash": lb.SAMPLE_CASH})
    (hc.home() / "sample_cash").write_text("1", encoding="utf-8")
    assert lb.import_csv(POSITIONS)["cash_set"]
    assert lb.sample_count() == 0 and lb.replay()["cash"] == pytest.approx(1550.0, abs=0.01)


def test_rows_that_cannot_be_followed_are_named():
    got = lb.import_csv(HEAD + holding("AAPL", "1", "$200.00", "$200.00") + holding("912797ZZ9", "5000", "$4,975.00", "$99.50")
                        + holding("KO", "4", "--", "--") + holding("BRKB", "1", "$400.00", "$400.00") + FOOT)
    assert got["added"] == 2 and "BRK.B" in lb.replay()["positions"]
    assert ["bond" in got["errors"][0], "no cost basis" in got["errors"][1]] == [True, True]


@pytest.mark.parametrize("day, shares", [("2026-03-09", 15.5), ("2026-03-10", 31.0)])
def test_a_split_counts_only_after_the_download(monkeypatch, day, shares):
    # An average cost says nothing about the price of its day, so only the day of the file decides
    monkeypatch.setattr(lb, "_splits_for", lambda spans: ({"AAPL": {"splits": [(day, 2.0)], "closes": {}}}, set()))
    monkeypatch.setattr(lb, "_ny_today", lambda: date(2026, 3, 11))
    lb.import_csv(POSITIONS)
    assert lb.replay()["positions"]["AAPL"]["qty"] == pytest.approx(shares)


HISTORY = HISTORY_HEAD + '''03/09/2026,"REINVESTMENT FIDELITY GOVERNMENT MONEY MARKET (SPAXX) (Cash)",SPAXX,FIDELITY GOVERNMENT MONEY MARKET,Cash,1,1.74,,,,-1.74,1.00,
03/06/2026,"DIVIDEND RECEIVED COCA COLA CO (KO) (Cash)",KO,COCA COLA CO,Cash,,0.000,,,,5.00,1.00,
03/06/2026,"REINVESTMENT COCA COLA CO (KO) (Cash)",KO,COCA COLA CO,Cash,80.00,0.0625,,,,-5.00,1.00,
03/05/2026,"YOU BOUGHT CLOSING TRANSACTION PUT (MSFT) MICROSOFT CORP APR 17 26 $300 (100 SHS) (Margin)", -MSFT260417P300,PUT (MSFT) MICROSOFT CORP,Margin,1.00,1,0.65,0.03,,-100.68,1.00,03/06/2026
02/23/2026,"EXPIRED CALL (KO) COCA COLA CO FEB 20 26 $90 as of Feb-20-2026 CALL (KO) COCA COLA CO FEB 20 26 $90 (100 SHS) (Margin)", -KO260220C90,CALL (KO) COCA COLA CO,Margin,,1,,,,0.00,1.00,
02/03/2026,"YOU SOLD OPENING TRANSACTION CALL (KO) COCA COLA CO FEB 20 26 $90 (100 SHS) (Margin)", -KO260220C90,CALL (KO) COCA COLA CO,Margin,0.40,-1,0.65,0.03,,39.32,1.00,02/04/2026
02/03/2026,"YOU SOLD OPENING TRANSACTION PUT (MSFT) MICROSOFT CORP APR 17 26 $300 (100 SHS) (Margin)", -MSFT260417P300,PUT (MSFT) MICROSOFT CORP,Margin,2.50,-2,1.30,0.06,,498.64,1.00,02/04/2026
02/02/2026,"YOU BOUGHT COCA COLA CO (KO) (Cash)",KO,COCA COLA CO,Cash,70.00,100,,,,"-7,000.00",1.00,02/03/2026
02/01/2026,"ELECTRONIC FUNDS TRANSFER RECEIVED (Cash)",,No Description,Cash,,0.000,,,,10000.00,1.00,


"Date downloaded 03/09/2026 08:27 pm"
'''


def test_history_is_replayed_fill_by_fill():
    got = lb.import_csv(HISTORY)
    assert (got["parsed"], got["errors"]) == (6, []) and "cash" not in got
    st = lb.replay()
    assert {k: p["qty"] for k, p in st["positions"].items()} == {"KO": 100.0625, "MSFT  260417P00300000": -1}
    assert st["realized"] == pytest.approx(40 + 150) and not st["orphan_closes"]
    ended = next(t for t in lb.load_trades() if t.get("ends"))
    assert (ended["ends"], ended["date"][:10]) == ("Expiration", "2026-02-20")
    assert sum(t["fees"] for t in lb.load_trades()) == pytest.approx(0.68 + 0.68 + 1.36)


def test_history_with_account_columns_and_an_assignment():
    got = lb.import_csv('''Run Date,Account,Account Number,Action,Symbol,Description,Type,Quantity,Price ($),Commission ($),Fees ($),Amount ($),Settlement Date
02/23/2026,Made Up,X00000001,"YOU BOUGHT ASSIGNED PUTS AS OF 02-20-26 COCA COLA CO (KO) (Cash)",KO,COCA COLA CO,Cash,100,75.00,,,-7500.00,02/24/2026
02/23/2026,Made Up,X00000001,"ASSIGNED as of Feb-20-2026 PUT (KO) COCA COLA CO FEB 20 26 $75 (100 SHS) (Cash)", -KO260220P75,PUT (KO) COCA COLA CO,Cash,1,,,,0.00,
02/03/2026,Made Up,X00000001,"YOU SOLD OPENING TRANSACTION PUT (KO) COCA COLA CO FEB 20 26 $75 (100 SHS) (Cash)", -KO260220P75,PUT (KO) COCA COLA CO,Cash,-1,1.10,0.65,0.03,109.32,02/04/2026
''')
    assert got["errors"] == []
    st = lb.replay()
    assert {k: (p["qty"], p["avg"]) for k, p in st["positions"].items()} == {"KO": (100, 75)}
    assert [t["ends"] for t in lb.load_trades() if t.get("ends")] == ["Assignment"]
    assert [t["date"][:10] for t in lb.load_trades() if t.get("delivered")] == ["2026-02-20"]


def test_what_is_no_trade_is_named():
    got = lb.import_csv(HISTORY_HEAD + '''03/05/2026,"BUY CANCEL COCA COLA CO (KO) (Cash)",KO,COCA COLA CO,Cash,70.00,-10,,,,700.00,1.00,
03/05/2026,"MERGER MER PAYOUT COCA COLA CO (KO) (Cash)",KO,COCA COLA CO,Cash,,-10,,,,700.00,1.00,
03/04/2026,"YOU BOUGHT COCA COLA CO (KO) (Cash)",KO,COCA COLA CO,Cash,70.00,10,,,,-700.00,1.00,
''')
    assert got["added"] == 1 and "cancelled" in got["errors"][0] and "MERGER" in got["errors"][1]


def test_positions_and_history_are_not_counted_twice():
    lb.import_csv(HISTORY)
    refused = lb.import_csv(POSITIONS)
    assert refused["parsed"] == 0 and "counted twice" in refused["errors"][0] and len(lb.load_trades()) == 6
    assert lb.import_csv(POSITIONS, replace=True)["added"] == 4 and len(lb.load_trades()) == 4
    late = HISTORY.replace("02/02/2026", "03/10/2026")
    got = lb.import_csv(late)
    assert (got["added"], got["covered"], got["as_of"]) == (1, 5, "2026-03-09")
    assert lb.replay()["positions"]["KO"]["qty"] == 100


def test_other_csv_files_are_read_as_before():
    assert lb.import_csv(lb.template_csv())["added"] == 5
    assert lb.import_csv(lb.template_csv())["duplicates"] == 5
    assert lb.import_csv("nothing here")["parsed"] == 0


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_settings_page_script_can_be_read():
    page = Path(lb.__file__).parent / "options_analyzer" / "static" / "settings.html"
    for script in re.findall(r"<script>(.*?)</script>", page.read_text(encoding="utf-8"), re.S):
        run = subprocess.run(["node", "--check", "-"], input=script.encode("utf-8"), capture_output=True, timeout=60)
        assert run.returncode == 0, run.stderr.decode("utf-8", "replace")[:300]
