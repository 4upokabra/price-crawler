"""Writes one row per crawl to crawl_runs: speed, success rate, retries,
unchanged pages. The API serves them at /stats/crawls."""

import json
import logging
from datetime import UTC, datetime
from typing import Any, Self

from scrapy import Spider, signals
from scrapy.crawler import Crawler

from crawler import db

log = logging.getLogger(__name__)


def summarize(stats: dict[str, Any], started: datetime, finished: datetime) -> dict[str, Any]:
    attempts = stats.get("downloader/request_count", 0)
    ok = stats.get("downloader/response_status_count/200", 0)
    not_modified = stats.get("downloader/response_status_count/304", 0)
    minutes = max((finished - started).total_seconds() / 60, 1e-9)
    return {
        "requests": attempts,
        "responses_ok": ok,
        "not_modified": not_modified,
        # attempts that got no response and were not retried: pages lost
        # (with retries on, only those past RETRY_TIMES; with retries off, all)
        "failed": max(stats.get("downloader/exception_count", 0) - stats.get("retry/count", 0), 0),
        "retries": stats.get("retry/count", 0),
        "items": stats.get("item_scraped_count", 0),
        "price_changes": stats.get("items/price_changes", 0),
        "pages_per_min": round((ok + not_modified) / minutes, 1),
        # share of attempts (retries included) that got a usable answer
        "success_rate": round((ok + not_modified) / attempts, 4) if attempts else 0,
    }


class CrawlRunExtension:
    def __init__(self, crawler: Crawler) -> None:
        self.crawler = crawler
        self.started = datetime.now(UTC)

    @classmethod
    def from_crawler(cls, crawler: Crawler) -> Self:
        ext = cls(crawler)
        crawler.signals.connect(ext.spider_opened, signal=signals.spider_opened)
        crawler.signals.connect(ext.spider_closed, signal=signals.spider_closed)
        return ext

    def spider_opened(self, spider: Spider) -> None:
        self.started = datetime.now(UTC)

    def spider_closed(self, spider: Spider, reason: str) -> None:
        finished = datetime.now(UTC)
        stats = self.crawler.stats.get_stats()
        row = summarize(stats, self.started, finished)
        settings = self.crawler.settings
        row.update(
            run_id=settings.get("CRAWL_RUN_ID"),
            spider=spider.name,
            started_at=self.started,
            finished_at=finished,
            via_proxies=bool(settings.get("PROXY_LIST")),
            stats=json.dumps(
                {k: v for k, v in stats.items() if isinstance(v, int | float | str)}, default=str
            ),
        )
        log.info("crawl run: %s", {k: v for k, v in row.items() if k != "stats"})
        with db.connect() as conn:
            db.apply_schema(conn)
            conn.execute(
                """INSERT INTO crawl_runs (run_id, spider, started_at, finished_at, requests, responses_ok,
                       not_modified, failed, retries, items, price_changes, pages_per_min, success_rate,
                       via_proxies, stats)
                   VALUES (%(run_id)s, %(spider)s, %(started_at)s, %(finished_at)s, %(requests)s,
                       %(responses_ok)s, %(not_modified)s, %(failed)s, %(retries)s, %(items)s,
                       %(price_changes)s, %(pages_per_min)s, %(success_rate)s, %(via_proxies)s, %(stats)s)""",
                row,
            )
