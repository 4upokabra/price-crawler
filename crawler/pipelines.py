"""Item pipelines: validate -> deduplicate -> Postgres (product + price history)."""

import logging
from decimal import Decimal
from typing import Any, Self

from itemadapter import ItemAdapter
from scrapy import Spider
from scrapy.crawler import Crawler
from scrapy.exceptions import DropItem

from crawler import db

log = logging.getLogger(__name__)


class ValidatePipeline:
    """Normalization happened in the parsers; here the item must make sense."""

    def process_item(self, item: Any, spider: Spider) -> Any:
        a = ItemAdapter(item)
        if not a.get("external_id") or not a.get("title"):
            raise DropItem(f"no id or title: {a.get('url')}")
        price = a.get("price")
        if not isinstance(price, Decimal) or price < 0:
            raise DropItem(f"bad price {price!r}: {a.get('url')}")
        if len(a.get("currency") or "") != 3:
            raise DropItem(f"bad currency {a.get('currency')!r}: {a.get('url')}")
        a["title"] = " ".join(a["title"].split())
        return item


class DedupPipeline:
    """Within one crawl a product can be reached by several URLs (category
    pages, pagination). The key is the shop's own id, not the URL."""

    def __init__(self) -> None:
        self.seen: set[tuple[str, str]] = set()

    def process_item(self, item: Any, spider: Spider) -> Any:
        a = ItemAdapter(item)
        key = (a["source"], a["external_id"])
        if key in self.seen:
            raise DropItem(f"duplicate {key}")
        self.seen.add(key)
        return item


class PostgresPipeline:
    BATCH = 100

    def __init__(self, crawler: Crawler) -> None:
        self.stats = crawler.stats
        self.pending = 0

    @classmethod
    def from_crawler(cls, crawler: Crawler) -> Self:
        return cls(crawler)

    def open_spider(self, spider: Spider) -> None:
        self.conn = db.connect()
        db.apply_schema(self.conn)
        self.cur = self.conn.cursor()

    def process_item(self, item: Any, spider: Spider) -> Any:
        if db.save_product(self.cur, ItemAdapter(item).asdict()):
            self.stats.inc_value("items/price_changes")
        self.pending += 1
        if self.pending >= self.BATCH:  # one commit per batch, not per item
            self.conn.commit()
            self.pending = 0
        return item

    def close_spider(self, spider: Spider) -> None:
        self.conn.commit()
        self.conn.close()
