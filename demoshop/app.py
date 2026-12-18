"""A tiny shop for the crawler to visit, with prices that change.

The public sandboxes never change their prices, so neither the price history
nor the incremental crawl would have anything to show. Here every "day"
(POST /admin/next-day) about 10% of the products get a new price, and product
pages answer 304 Not Modified to an unchanged ETag, as a real CDN would.

    uvicorn demoshop.app:app --port 8001
"""

import hashlib
import html

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

PRODUCTS = 200
PAGE_SIZE = 20
state = {"day": 0}

app = FastAPI(title="demo shop")


def price(product_id: int, day: int) -> float:
    """Base price, +5% for every day d <= day with (id + d) % 10 == 0."""
    base = 5 + (product_id * 37) % 100
    bumps = sum(1 for d in range(1, day + 1) if (product_id + d) % 10 == 0)
    return round(base * (1 + 0.05 * bumps), 2)


def product_html(product_id: int, day: int) -> str:
    stock = (product_id * 7) % 25
    availability = f"In stock ({stock} available)" if stock else "Out of stock"
    return (
        f"<html><body><article data-sku='SKU-{product_id:04d}'>"
        f"<h1>{html.escape(f'Demo product {product_id}')}</h1>"
        f"<p class='category'>Category {product_id % 5}</p>"
        f"<p class='price'>${price(product_id, day):.2f}</p>"
        f"<p class='stock'>{availability}</p></article></body></html>"
    )


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots() -> str:
    return "User-agent: *\nAllow: /\n"


@app.get("/catalogue", response_class=HTMLResponse)
def catalogue(page: int = 1) -> str:
    start = (page - 1) * PAGE_SIZE + 1
    ids = range(start, min(start + PAGE_SIZE, PRODUCTS + 1))
    links = "".join(f"<li><a class='product' href='/product/{i}'>Demo product {i}</a></li>" for i in ids)
    pages = (PRODUCTS + PAGE_SIZE - 1) // PAGE_SIZE
    nxt = f"<a class='next' href='/catalogue?page={page + 1}'>next</a>" if page < pages else ""
    return f"<html><body><ul>{links}</ul>{nxt}</body></html>"


@app.get("/product/{product_id}")
def product(product_id: int, request: Request) -> Response:
    if not 1 <= product_id <= PRODUCTS:
        return Response(status_code=404)
    body = product_html(product_id, state["day"])
    etag = '"' + hashlib.sha1(body.encode()).hexdigest()[:16] + '"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    return HTMLResponse(body, headers={"ETag": etag, "Cache-Control": "no-cache"})


@app.post("/admin/next-day")
def next_day() -> dict[str, int]:
    state["day"] += 1
    changed = sum(1 for i in range(1, PRODUCTS + 1) if price(i, state["day"]) != price(i, state["day"] - 1))
    return {"day": state["day"], "changed": changed}
