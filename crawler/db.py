"""Postgres: products, price history, crawl runs."""

import os
from importlib import resources
from typing import Any

import psycopg

SCHEMA = resources.files("crawler") / "schema.sql"


def dsn() -> str:
    return os.environ.get("DATABASE_URL", "postgresql://crawler:crawler@localhost:5432/crawler")


def connect() -> psycopg.Connection[Any]:
    conn = psycopg.connect(dsn(), autocommit=False)
    return conn


def apply_schema(conn: psycopg.Connection[Any]) -> None:
    with conn.cursor() as cur:
        cur.execute(SCHEMA.read_text(encoding="utf-8"))
    conn.commit()


UPSERT_PRODUCT = """
INSERT INTO products (source, external_id, url, title, category, currency, in_stock, rating)
VALUES (%(source)s, %(external_id)s, %(url)s, %(title)s, %(category)s, %(currency)s, %(in_stock)s, %(rating)s)
ON CONFLICT (source, external_id) DO UPDATE
SET url = EXCLUDED.url, title = EXCLUDED.title, category = EXCLUDED.category,
    in_stock = EXCLUDED.in_stock, rating = EXCLUDED.rating, last_seen = now()
RETURNING id
"""

# A price point is stored only when it differs from the last one: the history
# holds changes, not one row per crawl.
INSERT_PRICE = """
INSERT INTO prices (product_id, price)
SELECT %(product_id)s, %(price)s
WHERE NOT EXISTS (
    SELECT 1 FROM (
        SELECT price FROM prices WHERE product_id = %(product_id)s ORDER BY observed_at DESC LIMIT 1
    ) last WHERE last.price = %(price)s
)
"""


def save_product(cur: psycopg.Cursor[Any], item: dict[str, Any]) -> bool:
    """Upserts the product; returns True if a new price point was recorded."""
    cur.execute(UPSERT_PRODUCT, item)
    row = cur.fetchone()
    assert row is not None
    cur.execute(INSERT_PRICE, {"product_id": row[0], "price": item["price"]})
    return cur.rowcount == 1
