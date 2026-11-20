import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from pathlib import Path
import os

load_dotenv(Path(__file__).parent / ".env")

DB_URL = os.getenv("DATABASE_URL")

def get_connection() -> psycopg.Connection:
    try:
        return psycopg.connect(DB_URL, row_factory=dict_row)
    except psycopg.OperationalError as e:
        raise ValueError(f"Failed to connect to the database: {e}")