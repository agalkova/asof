"""Configure the read-only API server."""

from __future__ import annotations

import os

from dotenv import load_dotenv

from .api import create_app
from .dynamodb import DynamoDBRevisionStore
from .postgres import PostgresRevisionStore
from .storage import RevisionStore, SQLiteRevisionStore

load_dotenv()


def build_store() -> RevisionStore:
    database_url = os.getenv("ASOF_DATABASE_URL")
    table_name = os.getenv("ASOF_DYNAMODB_TABLE")
    if table_name:
        if database_url:
            raise ValueError("Set only one of ASOF_DYNAMODB_TABLE and ASOF_DATABASE_URL")
        return DynamoDBRevisionStore(
            table_name,
            region_name=os.getenv("AWS_REGION") or None,
            read_only=True,
        )
    if database_url:
        return PostgresRevisionStore(database_url, read_only=True)
    return SQLiteRevisionStore(
        os.getenv("ASOF_DATABASE_PATH", "data/asof.sqlite3"),
        read_only=True,
    )


app = create_app(build_store(), close_store=True)
