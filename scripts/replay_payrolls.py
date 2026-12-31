"""Replay the August 2008 payroll release using the saved ALFRED data."""

import csv
from pathlib import Path

from asof import RevisionHistory, SQLiteRevisionStore, VintageValue


SNAPSHOT = (
    Path(__file__).resolve().parents[1] / "docs/figures/data/payems-2008-08-revisions.csv"
)


def main() -> None:
    series_id, observation_date, as_of = "PAYEMS", "2008-08-01", "2008-09-12"
    with SNAPSHOT.open(newline="", encoding="utf-8") as file:
        revisions = tuple(
            VintageValue(row["vintage_date"], float(row["value_thousands"]))
            for row in csv.DictReader(file)
        )

    with SQLiteRevisionStore(":memory:") as store:
        store.save_history(RevisionHistory(series_id, observation_date, revisions))
        known = store.lookup_value_as_of(
            series_id=series_id, observation_date=observation_date, as_of_date=as_of
        ).revision
        latest = store.lookup_value_as_of(
            series_id=series_id,
            observation_date=observation_date,
            as_of_date=revisions[-1].vintage_date,
        ).revision

    if known is None or latest is None:
        raise RuntimeError("The payroll snapshot is missing a value for this comparison")

    print(f"{series_id}, August 2008 (thousands of jobs)")
    print(f"Known on {as_of}: {known.value:,.0f} (released {known.vintage_date})")
    print(f"Latest in the snapshot: {latest.value:,.0f} (vintage {latest.vintage_date})")
    print(f"Revision since {as_of}: {latest.value - known.value:+,.0f}")


if __name__ == "__main__":
    main()
