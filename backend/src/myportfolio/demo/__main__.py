"""``python -m myportfolio.demo``: print the demo ledger summary (``make demo-summary``)."""

from myportfolio.demo.ledger import build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.demo.summary import summarize


def main() -> None:
    summary = summarize(build_demo_ledger(load_snapshot()))
    print(
        f"Demo ledger: {summary['entries']} entries, {summary['instruments']} instruments, "
        f"prices as of {summary['as_of']}, "
        f"trades {summary['first_entry']} to {summary['last_entry']}"
    )
    for account in summary["accounts"]:  # type: ignore[attr-defined]
        cash = ", ".join(f"{amount} {currency}" for currency, amount in account["cash"].items())
        print(
            f"  {account['name']:<18} {account['kind']:<8} {account['entries']:>3} entries "
            f"{account['positions']:>3} positions  cash: {cash or '-'}"
        )


if __name__ == "__main__":
    main()
