"""Read API over what the crawler collected."""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from crawler import db

pool: ConnectionPool | None = None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    global pool
    pool = ConnectionPool(db.dsn(), min_size=1, max_size=10, kwargs={"row_factory": dict_row})
    with pool.connection() as conn:
        db.apply_schema(conn)
    yield
    pool.close()


app = FastAPI(title="price-crawler API", version="0.1.0", lifespan=lifespan)


def cursor() -> Iterator[Any]:
    assert pool is not None
    with pool.connection() as conn, conn.cursor() as cur:
        yield cur


Cur = Annotated[Any, Depends(cursor)]

# the current price is the newest point of the history
PRODUCT_SQL = """
SELECT p.id, p.source, p.external_id, p.url, p.title, p.category, p.currency, p.in_stock, p.rating,
       p.first_seen, p.last_seen, last.price, last.observed_at AS price_since
FROM products p
LEFT JOIN LATERAL (
    SELECT price, observed_at FROM prices WHERE product_id = p.id ORDER BY observed_at DESC LIMIT 1
) last ON true
"""


@app.get("/products")
def list_products(
    cur: Cur,
    source: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    conditions: list[str] = ["true"]
    params: dict[str, object] = {}
    if source:
        conditions.append("p.source = %(source)s")
        params["source"] = source
    if q:
        conditions.append("p.title ILIKE %(q)s")
        params["q"] = f"%{q}%"
    if min_price is not None:
        conditions.append("last.price >= %(min_price)s")
        params["min_price"] = min_price
    if max_price is not None:
        conditions.append("last.price <= %(max_price)s")
        params["max_price"] = max_price
    where = " AND ".join(conditions)
    cur.execute(f"SELECT count(*) AS n FROM ({PRODUCT_SQL} WHERE {where}) t", params)
    total = cur.fetchone()["n"]
    cur.execute(f"{PRODUCT_SQL} WHERE {where} ORDER BY p.id LIMIT %(limit)s OFFSET %(offset)s",
                {**params, "limit": limit, "offset": offset})  # fmt: skip
    return {"total": total, "items": cur.fetchall()}


@app.get("/products/{product_id}")
def get_product(product_id: int, cur: Cur) -> dict[str, Any]:
    cur.execute(f"{PRODUCT_SQL} WHERE p.id = %(id)s", {"id": product_id})
    row = cur.fetchone()
    if row is None:
        raise HTTPException(404, "product not found")
    return dict(row)


@app.get("/products/{product_id}/prices")
def price_history(product_id: int, cur: Cur) -> dict[str, Any]:
    cur.execute("SELECT 1 FROM products WHERE id = %(id)s", {"id": product_id})
    if cur.fetchone() is None:
        raise HTTPException(404, "product not found")
    cur.execute(
        "SELECT price, observed_at FROM prices WHERE product_id = %(id)s ORDER BY observed_at",
        {"id": product_id},
    )
    return {"product_id": product_id, "points": cur.fetchall()}


@app.get("/stats/crawls")
def crawl_stats(cur: Cur, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT id, run_id, spider, started_at, finished_at, requests, responses_ok, not_modified, failed,"
        " retries, items, price_changes, pages_per_min, success_rate, via_proxies"
        " FROM crawl_runs ORDER BY id DESC LIMIT %(limit)s",
        {"limit": limit},
    )
    return list(cur.fetchall())


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
