"""Scrapy settings. Politeness first: robots.txt, AutoThrottle, a small
per-domain concurrency, an honest User-Agent by default."""

import os
from datetime import UTC, datetime

BOT_NAME = "price_crawler"
SPIDER_MODULES = ["crawler.spiders"]
NEWSPIDER_MODULE = "crawler.spiders"

ROBOTSTXT_OBEY = True
USER_AGENT = "price-crawler/0.1 (+https://github.com/4upokabra/price-crawler)"
USER_AGENT_ROTATION = os.getenv("USER_AGENT_ROTATION", "false").lower() == "true"

CONCURRENT_REQUESTS = 16
CONCURRENT_REQUESTS_PER_DOMAIN = 4
DOWNLOAD_DELAY = 0.25
DOWNLOAD_TIMEOUT = 20
# AutoThrottle adapts the delay to the server's latency: a slow server gets fewer requests.
AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 0.5
AUTOTHROTTLE_MAX_DELAY = 10
AUTOTHROTTLE_TARGET_CONCURRENCY = 2.0

RETRY_ENABLED = os.getenv("RETRY_ENABLED", "true").lower() == "true"
RETRY_TIMES = 3
RETRY_HTTP_CODES = [408, 429, 500, 502, 503, 504, 522, 524]

# Proxy pool: "http://host:port,http://host2:port"; empty means direct.
PROXY_LIST = os.getenv("PROXY_LIST", "")
PROXY_MAX_FAILURES = 3
PROXY_COOLDOWN = 60

DOWNLOADER_MIDDLEWARES = {
    "scrapy.downloadermiddlewares.useragent.UserAgentMiddleware": None,
    "crawler.middlewares.RotatingUserAgentMiddleware": 400,
    "crawler.middlewares.ConditionalGetMiddleware": 580,
    "crawler.middlewares.ProxyPoolMiddleware": 740,  # before HttpProxyMiddleware (750)
}
ITEM_PIPELINES = {
    "crawler.pipelines.ValidatePipeline": 100,
    "crawler.pipelines.DedupPipeline": 200,
    "crawler.pipelines.PostgresPipeline": 300,
}
EXTENSIONS = {"crawler.extensions.CrawlRunExtension": 500}

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
CRAWL_RUN_ID = os.getenv("CRAWL_RUN_ID") or datetime.now(UTC).strftime("%Y%m%dT%H%M%S")

# URL queue and seen-set in Redis (scrapy-redis): several crawler processes can
# share one crawl, and a crashed crawl resumes with the same CRAWL_RUN_ID.
if os.getenv("REDIS_SCHEDULER", "true").lower() == "true":
    SCHEDULER = "scrapy_redis.scheduler.Scheduler"
    DUPEFILTER_CLASS = "scrapy_redis.dupefilter.RFPDupeFilter"
    SCHEDULER_PERSIST = True
    SCHEDULER_QUEUE_KEY = f"%(spider)s:{CRAWL_RUN_ID}:requests"
    SCHEDULER_DUPEFILTER_KEY = f"%(spider)s:{CRAWL_RUN_ID}:dupefilter"

TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
FEED_EXPORT_ENCODING = "utf-8"
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
