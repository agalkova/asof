import unittest
from unittest.mock import Mock, patch

import requests

from asof import RevisionHistory, VintageValue
from asof.fred import (
    FredApiError,
    MAX_VINTAGE_DATES_PER_RESPONSE,
    VintageLimitError,
    compare_vintages,
    get_observation,
    get_revision_histories,
    get_revision_histories_chunked,
    get_revision_history,
)


def response_with(value, *, realtime_start="2008-09-12", realtime_end="2008-09-12"):
    response = Mock()
    response.json.return_value = {
        "observations": [
            {
                "realtime_start": realtime_start,
                "realtime_end": realtime_end,
                "date": "2008-08-01",
                "value": value,
            }
        ]
    }
    return response


class FredTests(unittest.TestCase):
    @patch("asof.fred.requests.get")
    def test_get_observation_sends_point_in_time_parameters(self, mock_get):
        mock_get.return_value = response_with("137473")

        observation = get_observation(
            series_id="PAYEMS",
            observation_date="2008-08-01",
            as_of_date="2008-09-12",
            api_key="test-key",
        )

        self.assertEqual(observation.value, 137473.0)
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["realtime_start"], "2008-09-12")
        self.assertEqual(params["realtime_end"], "2008-09-12")

    @patch("asof.fred.requests.get")
    def test_compare_vintages_calculates_current_minus_historical(self, mock_get):
        mock_get.side_effect = [
            response_with("137473"),
            response_with(
                "137211",
                realtime_start="2026-10-22",
                realtime_end="2026-10-22",
            ),
        ]

        comparison = compare_vintages(
            series_id="PAYEMS",
            observation_date="2008-08-01",
            historical_as_of="2008-09-12",
            api_key="test-key",
        )

        self.assertEqual(comparison.historical.value, 137473.0)
        self.assertEqual(comparison.current.value, 137211.0)
        self.assertEqual(comparison.revision, -262.0)
        current_params = mock_get.call_args_list[1].kwargs["params"]
        self.assertNotIn("realtime_start", current_params)
        self.assertNotIn("realtime_end", current_params)

    @patch("asof.fred.requests.get")
    def test_get_revision_history_parses_and_sorts_changed_values(self, mock_get):
        response = Mock()
        response.json.return_value = {
            "observations": [
                {
                    "date": "2008-08-01",
                    "PAYEMS_20081107": "137423",
                    "PAYEMS_20080905": "137473",
                    "PAYEMS_20081003": "137477",
                }
            ]
        }
        mock_get.return_value = response

        history = get_revision_history(
            series_id="PAYEMS",
            observation_date="2008-08-01",
            api_key="test-key",
        )

        self.assertEqual(
            [revision.vintage_date for revision in history.revisions],
            ["2008-09-05", "2008-10-03", "2008-11-07"],
        )
        self.assertEqual(history.initial.value, 137473.0)
        self.assertEqual(history.current.value, 137423.0)
        self.assertEqual(history.total_revision, -50.0)
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["output_type"], 3)
        self.assertEqual(params["realtime_end"], "9999-12-31")

    @patch("asof.fred.requests.get")
    def test_get_revision_history_rejects_an_empty_history(self, mock_get):
        response = Mock()
        response.json.return_value = {"observations": [{"date": "1900-01-01"}]}
        mock_get.return_value = response

        with self.assertRaisesRegex(ValueError, "has no revision history"):
            get_revision_history(
                series_id="PAYEMS",
                observation_date="1900-01-01",
                api_key="test-key",
            )

    @patch("asof.fred.requests.get")
    def test_get_revision_histories_parses_multiple_observations(self, mock_get):
        response = Mock()
        response.json.return_value = {
            "observations": [
                {
                    "date": "2008-09-01",
                    "PAYEMS_20081003": "136978",
                    "PAYEMS_20081107": "136882",
                },
                {
                    "date": "2008-08-01",
                    "PAYEMS_20080905": "137473",
                },
            ]
        }
        mock_get.return_value = response

        histories = get_revision_histories(
            series_id="PAYEMS",
            observation_start="2008-08-01",
            observation_end="2008-09-01",
            api_key="test-key",
        )

        self.assertEqual(
            [history.observation_date for history in histories],
            ["2008-08-01", "2008-09-01"],
        )
        self.assertEqual([len(history.revisions) for history in histories], [1, 2])
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["observation_start"], "2008-08-01")
        self.assertEqual(params["observation_end"], "2008-09-01")

    @patch("asof.fred.requests.get")
    def test_get_revision_histories_skips_dates_without_a_published_value(self, mock_get):
        # The October 2025 household survey was never collected.
        response = Mock()
        response.json.return_value = {
            "observations": [
                {"date": "2025-09-01", "UNRATE_20251120": "4.4"},
                {"date": "2025-10-01", "UNRATE_20251216": "."},
                {"date": "2025-11-01", "UNRATE_20251216": "4.6"},
            ]
        }
        mock_get.return_value = response

        with self.assertLogs("asof.fred", level="WARNING") as logs:
            histories = get_revision_histories(
                series_id="UNRATE",
                observation_start="2025-09-01",
                observation_end="2025-11-01",
                api_key="test-key",
            )

        self.assertEqual(
            [history.observation_date for history in histories],
            ["2025-09-01", "2025-11-01"],
        )
        self.assertEqual(len(logs.output), 1)
        self.assertIn("UNRATE", logs.output[0])
        self.assertIn("2025-10-01", logs.output[0])

    @patch("asof.fred.requests.get")
    def test_skipped_dates_are_summarized_in_one_warning(self, mock_get):
        response = Mock()
        response.json.return_value = {
            "observations": [
                {"date": f"2025-01-0{day}", "DGS10_20250110": "."} for day in range(1, 6)
            ]
        }
        mock_get.return_value = response

        with self.assertLogs("asof.fred", level="WARNING") as logs:
            histories = get_revision_histories(
                series_id="DGS10",
                observation_start="2025-01-01",
                observation_end="2025-01-05",
                api_key="test-key",
            )

        self.assertEqual(histories, ())
        self.assertEqual(len(logs.output), 1)
        self.assertIn("2025-01-01, 2025-01-02, 2025-01-03 and 2 more", logs.output[0])

    @patch("asof.fred.requests.get")
    def test_get_revision_histories_rejects_a_capped_response(self, mock_get):
        response = Mock()
        response.json.return_value = {
            "observations": [
                {
                    "date": "2008-08-01",
                    **{
                        f"PAYEMS_{vintage:08d}": "137473"
                        for vintage in range(MAX_VINTAGE_DATES_PER_RESPONSE)
                    },
                }
            ]
        }
        mock_get.return_value = response

        with self.assertRaisesRegex(VintageLimitError, "2,000-vintage limit"):
            get_revision_histories(
                series_id="PAYEMS",
                observation_start="2008-08-01",
                observation_end="2008-09-01",
                api_key="test-key",
            )

    @patch("asof.fred.get_revision_histories")
    def test_chunked_histories_split_a_capped_range(self, mock_get_histories):
        august = RevisionHistory(
            series_id="PAYEMS",
            observation_date="2008-08-01",
            revisions=(VintageValue("2008-09-05", 137473.0),),
        )
        september = RevisionHistory(
            series_id="PAYEMS",
            observation_date="2008-09-01",
            revisions=(VintageValue("2008-10-03", 136978.0),),
        )
        mock_get_histories.side_effect = [
            VintageLimitError("capped"),
            (august,),
            (september,),
        ]

        histories = get_revision_histories_chunked(
            series_id="PAYEMS",
            observation_start="2008-08-01",
            observation_end="2008-09-01",
            api_key="test-key",
        )

        self.assertEqual(histories, (august, september))
        ranges = [
            (
                call.kwargs["observation_start"],
                call.kwargs["observation_end"],
            )
            for call in mock_get_histories.call_args_list
        ]
        self.assertEqual(
            ranges,
            [
                ("2008-08-01", "2008-09-01"),
                ("2008-08-01", "2008-08-16"),
                ("2008-08-17", "2008-09-01"),
            ],
        )

    @patch("asof.fred.get_revision_histories")
    def test_chunked_histories_report_a_single_day_that_is_still_capped(
        self,
        mock_get_histories,
    ):
        mock_get_histories.side_effect = VintageLimitError("capped")

        with self.assertRaisesRegex(
            VintageLimitError,
            "PAYEMS on 2008-08-01 exceeds",
        ):
            get_revision_histories_chunked(
                series_id="PAYEMS",
                observation_start="2008-08-01",
                observation_end="2008-08-01",
                api_key="test-key",
            )

    @patch("asof.fred.requests.get")
    def test_missing_observation_has_a_clear_error(self, mock_get):
        response = Mock()
        response.json.return_value = {"observations": []}
        mock_get.return_value = response

        with self.assertRaisesRegex(ValueError, "Expected one PAYEMS observation"):
            get_observation(
                series_id="PAYEMS",
                observation_date="1900-01-01",
                api_key="test-key",
            )

    @patch("asof.fred.requests.get")
    def test_api_error_does_not_add_the_key_to_our_error_message(self, mock_get):
        response = requests.Response()
        response.status_code = 401
        response.url = (
            "https://api.stlouisfed.org/fred/series/observations"
            "?series_id=PAYEMS&api_key=secret-test-key"
        )
        mock_get.return_value = response

        with self.assertRaises(FredApiError) as caught:
            get_observation(
                series_id="PAYEMS",
                observation_date="2008-08-01",
                api_key="secret-test-key",
            )

        self.assertNotIn("secret-test-key", str(caught.exception))
        self.assertEqual(str(caught.exception), "FRED request failed with HTTP status 401")


if __name__ == "__main__":
    unittest.main()
