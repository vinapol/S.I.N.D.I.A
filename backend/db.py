import time

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from pathlib import Path
import os

load_dotenv(Path(__file__).parent / ".env")

DB_URL = os.getenv("DATABASE_URL")


def get_connection(retries: int = 3, delay: float = 0.35) -> psycopg.Connection:
    """Connexion Postgres avec retries courts (évite les Failed to fetch brefs)."""
    last: Exception | None = None
    for attempt in range(max(1, retries)):
        try:
            return psycopg.connect(
                DB_URL,
                row_factory=dict_row,
                connect_timeout=5,
            )
        except psycopg.OperationalError as e:
            last = e
            if attempt + 1 < retries:
                time.sleep(delay * (attempt + 1))
    raise ValueError(f"Failed to connect to the database: {last}")