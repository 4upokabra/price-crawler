from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from scrapy.exceptions import DropItem

from crawler.extensions import summarize
from crawler.items import ProductItem
from crawler.pipelines import DedupPipeline, ValidatePipeline


def item(**overrides: object) -> ProductItem:
    data = {
        "source": "books", "external_id": "upc1", "url": "u", "title": "  A   Light ",
        "price": Decimal("1.00"), "currency": "GBP", "in_stock": 1, "rating": 3, "category": "Poetry",
    }  # fmt: skip
    data.update(overrides)
    return ProductItem(**data)


def test_validate_normalizes_title() -> None:
    assert ValidatePipeline().process_item(item(), None)["title"] == "A Light"


@pytest.mark.parametrize(
    "bad", [{"title": ""}, {"external_id": ""}, {"price": Decimal("-1")}, {"price": 3.5}, {"currency": "£"}]
)
def test_validate_drops_broken_items(bad: dict[str, object]) -> None:
    with pytest.raises(DropItem):
        ValidatePipeline().process_item(item(**bad), None)


def test_dedup_by_shop_id_not_url() -> None:
    pipeline = DedupPipeline()
    pipeline.process_item(item(url="a"), None)
    with pytest.raises(DropItem):
        pipeline.process_item(item(url="b"), None)
    pipeline.process_item(item(external_id="upc2"), None)


def test_crawl_summary() -> None:
    started = datetime(2026, 1, 1, tzinfo=UTC)
    stats = {
        "downloader/request_count": 110,
        "downloader/response_status_count/200": 60,
        "downloader/response_status_count/304": 40,
        "retry/count": 10,
        "downloader/exception_count": 12,
        "item_scraped_count": 60,
    }
    row = summarize(stats, started, started + timedelta(minutes=2))
    assert row["pages_per_min"] == 50.0
    assert row["success_rate"] == pytest.approx(100 / 110, abs=1e-4)
    assert row["not_modified"] == 40
    assert row["failed"] == 2  # 12 errors, 10 of them retried
