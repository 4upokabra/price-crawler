"""The local demo shop: prices change every "day", so the price history and
the incremental crawl (only changed pages downloaded) can be seen at work."""

import os
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlparse

import scrapy
from scrapy.http import Response

from crawler.items import ProductItem
from crawler.parsing import demoshop_detail, demoshop_list

BASE = os.getenv("DEMOSHOP_URL", "http://localhost:8001")


class DemoShopSpider(scrapy.Spider):
    name = "demoshop"
    allowed_domains = [urlparse(BASE).hostname or "localhost"]
    start_urls = [f"{BASE}/catalogue?page=1"]

    def parse(self, response: Response, **kwargs: Any) -> Iterator[scrapy.Request]:
        products, next_page = demoshop_list(response.text, response.url)
        for url in products:
            yield response.follow(url, self.parse_product, meta={"conditional": True})
        if next_page:
            yield response.follow(next_page, self.parse)

    def parse_product(self, response: Response) -> Iterator[ProductItem]:
        yield ProductItem.from_product(demoshop_detail(response.text, response.url))
