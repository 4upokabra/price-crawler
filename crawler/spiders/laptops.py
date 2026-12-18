"""webscraper.io e-commerce test site, "AJAX" catalogue: products are drawn by
JavaScript and the pagination is buttons, not links. Two spiders, same data:

* laptops_browser: Playwright (scrapy-playwright) renders the page and clicks
  through the pages, like a user.
* laptops_json: the page ships its whole catalogue as JSON in a data-items
  attribute for its own script, so one plain HTTP request is enough.

The README compares their speed: check for embedded JSON or the XHR the page
calls before reaching for a browser.
"""

from collections.abc import AsyncIterator, Iterator
from typing import Any

import scrapy
from scrapy.http import Response
from scrapy_playwright.page import PageMethod

from crawler.items import ProductItem
from crawler.parsing import laptop_cards, laptop_json

URL = "https://webscraper.io/test-sites/e-commerce/ajax/computers/laptops"


class LaptopsBrowserSpider(scrapy.Spider):
    name = "laptops_browser"
    allowed_domains = ["webscraper.io"]
    custom_settings = {
        "DOWNLOAD_HANDLERS": {
            "http": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
            "https": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
        },
        "PLAYWRIGHT_BROWSER_TYPE": "chromium",
        "PLAYWRIGHT_LAUNCH_OPTIONS": {"headless": True},
        "CONCURRENT_REQUESTS": 1,
    }

    async def start(self) -> AsyncIterator[scrapy.Request]:
        yield scrapy.Request(
            URL,
            meta={
                "playwright": True,
                "playwright_include_page": True,
                "playwright_page_methods": [PageMethod("wait_for_selector", ".thumbnail")],
            },
            errback=self.close_page,
        )

    async def parse(self, response: Response, **kwargs: Any) -> AsyncIterator[ProductItem]:
        page = response.meta["playwright_page"]
        seen: set[str] = set()
        try:
            for _ in range(100):  # safety limit
                for product in laptop_cards(await page.content(), response.url):
                    if product.external_id not in seen:
                        seen.add(product.external_id)
                        yield ProductItem.from_product(product)
                self.crawler.stats.inc_value("browser/pages")
                next_button = page.locator(".pager .next")
                if await next_button.is_disabled():
                    break
                first = await page.locator(".thumbnail a.title").first.get_attribute("href")
                await next_button.click()
                # the page is re-rendered in place: wait until the first card changes
                await page.wait_for_function(
                    "prev => document.querySelector('.thumbnail a.title')?.getAttribute('href') !== prev",
                    arg=first,
                )
        finally:
            await page.close()

    async def close_page(self, failure: Any) -> None:
        page = failure.request.meta.get("playwright_page")
        if page:
            await page.close()


class LaptopsJsonSpider(scrapy.Spider):
    name = "laptops_json"
    allowed_domains = ["webscraper.io"]
    start_urls = [URL]

    def parse(self, response: Response, **kwargs: Any) -> Iterator[ProductItem]:
        for product in laptop_json(response.text, response.url):
            yield ProductItem.from_product(product)
