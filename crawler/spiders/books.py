"""books.toscrape.com: static HTML, plain Scrapy.

Catalogue pages are always fetched (they are how new products are found);
product pages are fetched conditionally (ETag): an unchanged page costs a
304 with no body and is not parsed again."""

from collections.abc import Iterator
from typing import Any

import scrapy
from scrapy.http import Response

from crawler.items import ProductItem
from crawler.parsing import books_detail, books_list


class BooksSpider(scrapy.Spider):
    name = "books"
    allowed_domains = ["books.toscrape.com"]
    start_urls = ["https://books.toscrape.com/catalogue/page-1.html"]

    def parse(self, response: Response, **kwargs: Any) -> Iterator[scrapy.Request]:
        products, next_page = books_list(response.text, response.url)
        for url in products:
            yield response.follow(url, self.parse_book, meta={"conditional": True})
        if next_page:
            yield response.follow(next_page, self.parse)

    def parse_book(self, response: Response) -> Iterator[ProductItem]:
        yield ProductItem.from_product(books_detail(response.text, response.url))
