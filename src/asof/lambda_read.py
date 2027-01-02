"""Serve the PAYEMS point-in-time lookup through API Gateway."""

import json
import os
from functools import lru_cache

from mangum import Mangum

from .api import create_app
from .dynamodb import DynamoDBRevisionStore


PAYROLL_ROUTE = "GET /series/PAYEMS/observations/{observation_date}/value"


@lru_cache(maxsize=1)
def _adapter() -> Mangum:
    store = DynamoDBRevisionStore(os.environ["ASOF_DYNAMODB_TABLE"], read_only=True)
    # The execution environment owns the client across invocations.
    return Mangum(create_app(store), lifespan="off")


def handler(event: dict, context) -> dict:
    if event.get("version") != "2.0" or event.get("routeKey") != PAYROLL_ROUTE:
        return {
            "statusCode": 404,
            "headers": {"content-type": "application/json"},
            "body": json.dumps({"detail": "Not Found"}),
        }
    return _adapter()(event, context)
