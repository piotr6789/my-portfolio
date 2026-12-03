import subprocess
import sys

import pytest

from myportfolio.demo.ledger import DemoLedger, build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.demo.summary import summarize


@pytest.fixture(scope="module")
def ledger() -> DemoLedger:
    return build_demo_ledger(load_snapshot())


def test_summary_describes_every_account(ledger: DemoLedger) -> None:
    summary = summarize(ledger)
    assert summary["as_of"] == "2026-11-27"
    assert summary["instruments"] == 45
    assert summary["entries"] == len(ledger.entries)
    accounts = {a["id"]: a for a in summary["accounts"]}  # type: ignore[attr-defined]
    assert list(accounts) == ["ike", "pln", "eur", "usd", "futures"]
    assert sum(a["entries"] for a in accounts.values()) == len(ledger.entries)
    assert sum(a["positions"] for a in accounts.values()) == 45
    assert accounts["usd"]["positions"] == 22  # 14 plus the 8 crypto listings
    assert set(accounts["pln"]["cash"]) == {"GBP", "PLN"}  # a GBP balance left over from a trade


def test_amounts_are_plain_two_decimal_strings(ledger: DemoLedger) -> None:
    for account in summarize(ledger)["accounts"]:  # type: ignore[attr-defined]
        for amount in account["cash"].values():
            assert isinstance(amount, str)
            assert len(amount.split(".")[1]) == 2


def test_command_line_prints_the_overview() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "myportfolio.demo"], capture_output=True, text=True, check=True
    )
    assert "Demo ledger: 147 entries, 45 instruments" in result.stdout
    assert "Konto USD" in result.stdout
