"""Postgres: price history keeps changes only; the API over it. Needs DATABASE_URL (CI service)."""

import os
from decimal import Decimal

import pytest

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL is not set")


@pytest.fixture
def conn():
    from crawler import db

    with db.connect() as conn:
        db.apply_schema(conn)
        conn.execute("TRUNCATE products, prices, crawl_runs RESTART IDENTITY CASCADE")
        conn.commit()
        yield conn


def product(price: str, title: str = "Book") -> dict:
    return {"source": "books", "external_id": "upc1", "url": "u", "title": title, "category": "Poetry",
            "currency": "GBP", "in_stock": 3, "rating": 4, "price": Decimal(price)}  # fmt: skip


def test_history_stores_changes_only(conn) -> None:
    from crawler import db

    with conn.cursor() as cur:
        changes = [db.save_product(cur, product(p)) for p in ["10.00", "10.00", "12.50", "12.50", "10.00"]]
    conn.commit()
    assert changes == [True, False, True, False, True]
    assert conn.execute("SELECT count(*) FROM products").fetchone()[0] == 1
    assert [r[0] for r in conn.execute("SELECT price FROM prices ORDER BY observed_at")] == [
        Decimal("10.00"), Decimal("12.50"), Decimal("10.00"),
    ]  # fmt: skip


def test_api(conn) -> None:
    from fastapi.testclient import TestClient

    from api.main import app
    from crawler import db

    with conn.cursor() as cur:
        db.save_product(cur, product("10.00", "A Light in the Attic"))
        db.save_product(cur, product("12.00", "A Light in the Attic"))
        db.save_product(cur, {**product("3.00", "Other"), "external_id": "upc2"})
    conn.commit()

    with TestClient(app) as client:
        listing = client.get("/products", params={"q": "light"}).json()
        assert listing["total"] == 1
        item = listing["items"][0]
        assert Decimal(str(item["price"])) == Decimal("12.00")

        history = client.get(f"/products/{item['id']}/prices").json()["points"]
        assert [Decimal(str(p["price"])) for p in history] == [Decimal("10.00"), Decimal("12.00")]

        cheap = client.get("/products", params={"max_price": "5"}).json()
        assert [i["external_id"] for i in cheap["items"]] == ["upc2"]
        assert client.get("/products/999").status_code == 404
        assert client.get("/stats/crawls").json() == []
