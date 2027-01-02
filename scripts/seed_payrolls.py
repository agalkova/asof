"""Seed the August 2008 PAYEMS snapshot into an existing AsOf table."""

import argparse
import csv
from pathlib import Path

from asof import (
    DynamoDBRevisionStore,
    DynamoDBStoreError,
    RevisionHistory,
    VintageValue,
)

SNAPSHOT = (
    Path(__file__).resolve().parents[1]
    / "docs/figures/data/payems-2008-08-revisions.csv"
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table", required=True, help="Existing AsOf revision table")
    parser.add_argument(
        "--region", required=True, help="AWS region containing the table"
    )
    args = parser.parse_args()

    with SNAPSHOT.open(newline="", encoding="utf-8") as file:
        revisions = tuple(
            VintageValue(row["vintage_date"], float(row["value_thousands"]))
            for row in csv.DictReader(file)
        )
    history = RevisionHistory("PAYEMS", "2008-08-01", revisions)

    try:
        with DynamoDBRevisionStore(args.table, region_name=args.region) as store:
            store.seed_history(history)
    except DynamoDBStoreError as error:
        parser.exit(1, f"Could not seed {args.table}: {error}\n")
    print(
        f"{args.table} has the August 2008 PAYEMS snapshot ({len(revisions)} vintages)."
    )


if __name__ == "__main__":
    main()
