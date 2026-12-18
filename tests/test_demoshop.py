from decimal import Decimal

from fastapi.testclient import TestClient

from crawler.parsing import demoshop_detail, demoshop_list
from demoshop.app import PRODUCTS, app, price, state

client = TestClient(app)


def test_catalogue_and_product_parse() -> None:
    state["day"] = 0
    products, next_page = demoshop_list(client.get("/catalogue?page=1").text, "http://shop/catalogue?page=1")
    assert len(products) == 20
    assert next_page == "http://shop/catalogue?page=2"
    _, last_next = demoshop_list(client.get("/catalogue?page=10").text, "http://shop/catalogue?page=10")
    assert last_next is None

    product = demoshop_detail(client.get("/product/7").text, "http://shop/product/7")
    assert product.external_id == "SKU-0007"
    assert product.price == Decimal(str(price(7, 0)))


def test_etag_and_304() -> None:
    state["day"] = 0
    first = client.get("/product/3")
    etag = first.headers["ETag"]
    assert client.get("/product/3", headers={"If-None-Match": etag}).status_code == 304


def test_about_ten_percent_change_per_day() -> None:
    state["day"] = 0
    changed = client.post("/admin/next-day").json()["changed"]
    assert changed == PRODUCTS // 10
    state["day"] = 0
