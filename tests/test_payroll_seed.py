import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

from dynamodb_support import AVAILABLE, REGION, SKIP_REASON, TABLE_NAME, LocalDynamoDB

from asof import DynamoDBRevisionStore, RevisionHistory, VintageValue

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_payrolls.py"


@unittest.skipUnless(AVAILABLE, SKIP_REASON)
class PayrollSeedTests(unittest.TestCase):
    def setUp(self):
        self.local = LocalDynamoDB().start()
        self.addCleanup(self.local.stop)
        self.store = DynamoDBRevisionStore(TABLE_NAME, client=self.local.client)
        self.addCleanup(self.store.close)

    def seed(self):
        with patch(
            "sys.argv", [str(SCRIPT), "--table", TABLE_NAME, "--region", REGION]
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")

    def test_snapshot_is_queryable_and_can_be_seeded_twice(self):
        with patch("builtins.print"):
            self.seed()
            initial_items = self.local.items()
            self.seed()
        self.assertEqual(self.local.items(), initial_items)
        self.assertEqual(len(self.local.vintages()), 16)
        for as_of, expected in (("2008-09-12", 137473), ("2025-02-07", 137211)):
            result = self.store.lookup_value_as_of(
                series_id="PAYEMS", observation_date="2008-08-01", as_of_date=as_of
            )
            self.assertEqual(result.revision.value, expected)

    def test_seed_refuses_to_overwrite_a_different_history(self):
        self.store.save_history(
            RevisionHistory(
                "PAYEMS", "2008-08-01", (VintageValue("2008-09-05", 137473),)
            )
        )
        initial_items = self.local.items()
        with patch("sys.stderr"), self.assertRaises(SystemExit) as error:
            self.seed()
        self.assertEqual(error.exception.code, 1)
        self.assertEqual(self.local.items(), initial_items)
