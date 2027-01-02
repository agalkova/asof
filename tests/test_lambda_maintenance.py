import os
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

from dynamodb_support import AVAILABLE, REGION, SKIP_REASON, TABLE_NAME, LocalDynamoDB

from asof import (
    DynamoDBRevisionStore,
    RevisionHistory,
    VintageValue,
    clean_up_generations,
)

if AVAILABLE:
    from asof.lambda_maintenance import cleanup_handler, sync_handler


@unittest.skipUnless(AVAILABLE, SKIP_REASON)
class MaintenanceLambdaTests(unittest.TestCase):
    def setUp(self):
        local = LocalDynamoDB().start()
        self.addCleanup(local.stop)
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "AWS_DEFAULT_REGION": REGION,
                    "ASOF_DYNAMODB_TABLE": TABLE_NAME,
                    "ASOF_FRED_KEY_PARAMETER": "/asof/fred",
                },
            )
        )
        self.local = local

    def test_sync_reads_the_parameter_and_publishes_payroll(self):
        history = RevisionHistory(
            "PAYEMS", "2008-08-01", (VintageValue("2008-09-05", 137473),)
        )
        with (
            patch("asof.lambda_maintenance.datetime") as clock,
            patch("asof.lambda_maintenance._ssm_client") as ssm,
            patch(
                "asof.sync.get_revision_histories_chunked", return_value=(history,)
            ) as fetch,
        ):
            clock.now.return_value = datetime(2008, 9, 12, 14, tzinfo=UTC)
            ssm.return_value.get_parameter.return_value = {
                "Parameter": {"Value": "test-key"}
            }
            result = sync_handler({"series_id": "UNRATE"}, None)
        ssm.return_value.get_parameter.assert_called_once_with(
            Name="/asof/fred", WithDecryption=True
        )
        clock.now.assert_called_once_with(UTC)
        fetch.assert_called_once_with(
            series_id="PAYEMS",
            observation_start="2008-06-15",
            observation_end="2008-09-12",
            api_key="test-key",
        )
        self.assertEqual(result["observations"], 1)
        self.assertEqual(len(self.local.manifests()), 1)
        self.assertEqual(len(self.local.vintages()), 1)

    def test_cleanup_reserves_time_for_the_last_request(self):
        context = Mock()
        context.get_remaining_time_in_millis.return_value = 360_000
        with patch(
            "asof.lambda_maintenance.clean_up_generations", wraps=clean_up_generations
        ) as clean:
            result = cleanup_handler({}, context)
        self.assertEqual(clean.call_args.args[1], ("PAYEMS",))
        self.assertEqual(clean.call_args.kwargs["time_budget"], timedelta(minutes=1))
        self.assertEqual(result["failures"], ())

    def test_cleanup_removes_retired_vintages_and_keeps_the_active_history(self):
        first = VintageValue("2008-09-05", 137473)
        revised = VintageValue("2025-02-07", 137211)
        old = RevisionHistory("PAYEMS", "2008-08-01", (first,))
        current = RevisionHistory("PAYEMS", "2008-08-01", (first, revised))
        yesterday = datetime.now(UTC) - timedelta(days=1)
        with (
            DynamoDBRevisionStore(TABLE_NAME, client=self.local.client) as writer,
            patch("asof.dynamodb._utc_now", return_value=yesterday),
        ):
            writer.save_history(old)
            writer.save_history(current)
        context = Mock()
        context.get_remaining_time_in_millis.return_value = 840_000
        result = cleanup_handler({}, context)
        self.assertEqual(result["acknowledged_deletes"], 1)
        self.assertEqual(result["failures"], ())
        with DynamoDBRevisionStore(TABLE_NAME, client=self.local.client) as reader:
            self.assertEqual(
                reader.load_history(series_id="PAYEMS", observation_date="2008-08-01"),
                current,
            )

    def test_cleanup_surfaces_reported_failures(self):
        context = Mock()
        context.get_remaining_time_in_millis.return_value = 840_000
        summary = Mock(failures=(object(),), failed=1)
        with (
            patch("asof.lambda_maintenance.clean_up_generations", return_value=summary),
            self.assertRaisesRegex(RuntimeError, "cleanup failed"),
        ):
            cleanup_handler({}, context)
