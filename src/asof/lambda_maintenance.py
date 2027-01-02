"""Refresh PAYEMS and reclaim expired DynamoDB generations."""

import logging
import os
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import boto3

from .dynamodb import DynamoDBRevisionStore
from .dynamodb_cleanup import clean_up_generations
from .sync import sync_revision_histories

SERIES_ID = "PAYEMS"
LOGGER = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _ssm_client():
    return boto3.client("ssm")


def sync_handler(event, context) -> dict:
    """Refresh a rolling 90-day window of PAYEMS observations."""
    today = datetime.now(UTC).date()
    parameter = _ssm_client().get_parameter(
        Name=os.environ["ASOF_FRED_KEY_PARAMETER"],
        WithDecryption=True,
    )
    api_key = parameter["Parameter"]["Value"].strip()
    if not api_key:
        raise ValueError("The FRED key parameter is empty")

    with DynamoDBRevisionStore(os.environ["ASOF_DYNAMODB_TABLE"]) as store:
        result = sync_revision_histories(
            store=store,
            series_id=SERIES_ID,
            observation_start=(today - timedelta(days=89)).isoformat(),
            observation_end=today.isoformat(),
            api_key=api_key,
        )
    return asdict(result)


def cleanup_handler(event, context) -> dict:
    """Run one bounded pass and surface storage failures to Lambda."""
    # Leave time for an in-flight DynamoDB request to finish after the pass stops.
    remaining = context.get_remaining_time_in_millis() / 1000 - 5 * 60
    if remaining <= 0:
        raise RuntimeError("Too little time remains to start cleanup safely")
    with DynamoDBRevisionStore(os.environ["ASOF_DYNAMODB_TABLE"]) as store:
        result = clean_up_generations(
            store, (SERIES_ID,), time_budget=timedelta(seconds=min(remaining, 8 * 60))
        )
    if result.failures or result.stopped_early:
        raise RuntimeError(f"PAYEMS cleanup failed ({result.failed} failures)")
    if result.budget_exhausted:
        LOGGER.warning("PAYEMS cleanup reached its budget. Remaining work is deferred.")
    return asdict(result)
