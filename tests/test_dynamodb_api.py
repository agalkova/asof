import os
import runpy
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from asof import DynamoDBRevisionStore, RevisionHistory, VintageValue
from dynamodb_support import AVAILABLE, REGION, SKIP_REASON, TABLE_NAME, LocalDynamoDB


@unittest.skipUnless(AVAILABLE, SKIP_REASON)
class DynamoDBApiTests(unittest.TestCase):
    def test_server_rejects_conflicting_backend_settings(self):
        settings = {
            "ASOF_DYNAMODB_TABLE": TABLE_NAME,
            "ASOF_DATABASE_URL": "postgresql://localhost/asof",
        }
        with patch.dict(os.environ, settings, clear=True), patch("dotenv.load_dotenv"):
            with self.assertRaisesRegex(ValueError, "Set only one"):
                runpy.run_module("asof.server")

    def test_server_reads_the_payroll_vintage_from_dynamodb(self):
        local = LocalDynamoDB().start()
        self.addCleanup(local.stop)
        with DynamoDBRevisionStore(TABLE_NAME, client=local.client) as writer:
            writer.save_history(
                RevisionHistory(
                    "PAYEMS",
                    "2008-08-01",
                    (
                        VintageValue("2008-09-05", 137473),
                        VintageValue("2025-02-07", 137211),
                    ),
                )
            )

        settings = {
            "ASOF_DYNAMODB_TABLE": TABLE_NAME,
            "AWS_REGION": REGION,
            "AWS_ACCESS_KEY_ID": "testing",
            "AWS_SECRET_ACCESS_KEY": "testing",
        }
        with (
            patch.dict(os.environ, settings, clear=True),
            patch("dotenv.load_dotenv"),
            patch("asof.dynamodb.DynamoDBRevisionStore", wraps=DynamoDBRevisionStore) as store,
        ):
            app = runpy.run_module("asof.server")["app"]
            store.assert_called_once_with(TABLE_NAME, region_name=REGION, read_only=True)
            with TestClient(app) as client:
                self.assertEqual(client.get("/health").status_code, 200)
                path = "/series/PAYEMS/observations/2008-08-01/value"
                response = client.get(path, params={"as_of": "2008-09-12"})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.json(),
                    {
                        "series_id": "PAYEMS",
                        "observation_date": "2008-08-01",
                        "as_of": "2008-09-12",
                        "vintage_date": "2008-09-05",
                        "value": 137473.0,
                    },
                )
                before_release = client.get(path, params={"as_of": "2008-09-04"})
                self.assertEqual(before_release.status_code, 404)
                self.assertEqual(
                    before_release.json(),
                    {"detail": "PAYEMS for 2008-08-01 was not published by 2008-09-04"},
                )
                missing = client.get(
                    "/series/PAYEMS/observations/2008-09-01/value",
                    params={"as_of": "2025-02-07"},
                )
                self.assertEqual(missing.status_code, 404)
                self.assertEqual(
                    missing.json(),
                    {"detail": "No stored history for PAYEMS on 2008-09-01"},
                )
                latest = client.get(path, params={"as_of": "2025-02-07"})
                self.assertEqual(latest.status_code, 200)
                self.assertEqual(latest.json()["value"], 137211.0)
