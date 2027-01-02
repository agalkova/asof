import json
import os
import unittest
from unittest.mock import patch

from dynamodb_support import AVAILABLE, REGION, SKIP_REASON, TABLE_NAME, LocalDynamoDB

from asof import DynamoDBRevisionStore, RevisionHistory, VintageValue

try:
    from asof.lambda_read import PAYROLL_ROUTE, _adapter, handler
except ModuleNotFoundError as error:
    if error.name != "mangum":
        raise
    handler = None


@unittest.skipUnless(AVAILABLE, SKIP_REASON)
@unittest.skipIf(handler is None, "Install the lambda or dev extra to test the handler")
class PayrollLambdaTests(unittest.TestCase):
    def test_payroll_route_reads_the_expected_vintages(self):
        local = LocalDynamoDB().start()
        self.addCleanup(local.stop)
        self.addCleanup(_adapter.cache_clear)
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

        cases = (
            ("2008-08-01", "2008-09-12", 200, ("2008-09-05", 137473)),
            ("2008-08-01", "2025-02-07", 200, ("2025-02-07", 137211)),
            ("2008-08-01", "2008-09-04", 404, "was not published"),
            ("2008-09-01", "2025-02-07", 404, "No stored history"),
            ("2008-08-01", "invalid", 422, "as_of"),
        )
        with patch.dict(
            os.environ,
            {
                "ASOF_DYNAMODB_TABLE": TABLE_NAME,
                "AWS_DEFAULT_REGION": REGION,
            },
        ):
            for observation, as_of, status, expected in cases:
                with self.subTest(observation=observation, as_of=as_of):
                    path = f"/series/PAYEMS/observations/{observation}/value"
                    event = {
                        "version": "2.0",
                        "routeKey": PAYROLL_ROUTE,
                        "rawPath": path,
                        "rawQueryString": f"as_of={as_of}",
                        "headers": {
                            "host": "example.execute-api.us-east-1.amazonaws.com"
                        },
                        "requestContext": {
                            "http": {
                                "method": "GET",
                                "path": path,
                                "sourceIp": "192.0.2.1",
                            }
                        },
                    }
                    response = handler(event, None)
                    self.assertEqual(response["statusCode"], status)
                    body = json.loads(response["body"])
                    if status == 200:
                        self.assertEqual(
                            (body["vintage_date"], body["value"]), expected
                        )
                    else:
                        self.assertIn(expected, str(body["detail"]))

    @patch("asof.lambda_read._adapter")
    def test_other_routes_do_not_open_the_store(self, adapter):
        for route in (
            "POST /series/PAYEMS/observations/{observation_date}/value",
            "GET /health",
        ):
            with self.subTest(route=route):
                self.assertEqual(
                    handler({"version": "2.0", "routeKey": route}, None)["statusCode"],
                    404,
                )
        adapter.assert_not_called()
