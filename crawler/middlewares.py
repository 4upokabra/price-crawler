"""Downloader middlewares: proxy pool, User-Agent, conditional GET."""

import itertools
import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Self

from scrapy import Request, Spider
from scrapy.crawler import Crawler
from scrapy.exceptions import IgnoreRequest
from scrapy.http import Response

log = logging.getLogger(__name__)

# --- proxy pool ---------------------------------------------------------------


@dataclass
class ProxyState:
    url: str
    failures: int = 0
    banned_until: float = 0.0


@dataclass
class ProxyPool:
    """Round robin over healthy proxies. A proxy that fails `max_failures` times
    in a row is benched for `cooldown` seconds, then gets another chance."""

    urls: list[str]
    max_failures: int = 3
    cooldown: float = 60.0
    clock: Callable[[], float] = time.monotonic
    _states: dict[str, ProxyState] = field(init=False)
    _cycle: Any = field(init=False)

    def __post_init__(self) -> None:
        self._states = {u: ProxyState(u) for u in self.urls}
        self._cycle = itertools.cycle(self.urls)

    def pick(self) -> str | None:
        now = self.clock()
        for _ in range(len(self.urls)):
            url = next(self._cycle)
            if self._states[url].banned_until <= now:
                return url
        # every proxy is benched: use the one that comes back first
        return min(self._states.values(), key=lambda s: s.banned_until).url if self.urls else None

    def success(self, url: str) -> None:
        self._states[url].failures = 0

    def failure(self, url: str) -> bool:
        """Returns True if the proxy got benched by this failure."""
        state = self._states[url]
        state.failures += 1
        if state.failures >= self.max_failures:
            state.banned_until = self.clock() + self.cooldown
            state.failures = 0
            return True
        return False


# Statuses that mean "this exit is blocked or broken", not "this page is bad".
PROXY_FAILURE_STATUSES = {403, 407, 429, 502, 503, 504}


class ProxyPoolMiddleware:
    """Runs before HttpProxyMiddleware (750). Every attempt, including a retry
    of a failed request, picks a proxy again, so a retry goes out another exit."""

    def __init__(self, pool: ProxyPool, crawler: Crawler) -> None:
        self.pool = pool
        self.stats = crawler.stats

    @classmethod
    def from_crawler(cls, crawler: Crawler) -> Self:
        urls = [u.strip() for u in crawler.settings.get("PROXY_LIST", "").split(",") if u.strip()]
        pool = ProxyPool(
            urls,
            max_failures=crawler.settings.getint("PROXY_MAX_FAILURES", 3),
            cooldown=crawler.settings.getfloat("PROXY_COOLDOWN", 60),
        )
        return cls(pool, crawler)

    def process_request(self, request: Request, spider: Spider) -> None:
        if not self.pool.urls:
            return
        proxy = self.pool.pick()
        request.meta["proxy"] = proxy
        self.stats.inc_value(f"proxy/requests/{proxy}")

    def process_response(self, request: Request, response: Response, spider: Spider) -> Response:
        proxy = request.meta.get("proxy")
        if proxy in self.pool._states:
            if response.status in PROXY_FAILURE_STATUSES:
                self._fail(proxy)
            else:
                self.pool.success(proxy)
        return response

    def process_exception(self, request: Request, exception: Exception, spider: Spider) -> None:
        proxy = request.meta.get("proxy")
        if proxy in self.pool._states:
            self._fail(proxy)
        # returning None lets RetryMiddleware schedule the retry

    def _fail(self, proxy: str) -> None:
        self.stats.inc_value(f"proxy/failures/{proxy}")
        if self.pool.failure(proxy):
            self.stats.inc_value("proxy/benched")
            log.warning("proxy %s benched for %.0fs", proxy, self.pool.cooldown)


# --- User-Agent ---------------------------------------------------------------

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/18.1 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
]


class RotatingUserAgentMiddleware:
    """Off by default: an honest UA with a contact URL is the polite choice.
    USER_AGENT_ROTATION=True picks a browser UA per request (for sandboxes and
    sites whose terms allow it)."""

    def __init__(self, enabled: bool, own_ua: str) -> None:
        self.enabled = enabled
        self.own_ua = own_ua

    @classmethod
    def from_crawler(cls, crawler: Crawler) -> Self:
        return cls(crawler.settings.getbool("USER_AGENT_ROTATION"), crawler.settings.get("USER_AGENT"))

    def process_request(self, request: Request, spider: Spider) -> None:
        request.headers["User-Agent"] = random.choice(USER_AGENTS) if self.enabled else self.own_ua


# --- conditional GET (incremental crawling) ----------------------------------


class ValidatorStore:
    """ETag / Last-Modified per URL, in Redis: shared by all crawler processes."""

    def __init__(self, redis: Any, prefix: str = "validators") -> None:
        self.redis = redis
        self.prefix = prefix

    def get(self, url: str) -> dict[str, str]:
        raw = self.redis.hgetall(f"{self.prefix}:{url}")
        return {k.decode() if isinstance(k, bytes) else k: v.decode() if isinstance(v, bytes) else v
                for k, v in raw.items()}  # fmt: skip

    def put(self, url: str, etag: str | None, last_modified: str | None) -> None:
        values = {k: v for k, v in {"etag": etag, "last_modified": last_modified}.items() if v}
        if values:
            self.redis.hset(f"{self.prefix}:{url}", mapping=values)


class ConditionalGetMiddleware:
    """Pages marked meta['conditional']=True are requested with If-None-Match /
    If-Modified-Since. A 304 means nothing changed since the last crawl: the
    page is neither downloaded again nor parsed (IgnoreRequest, counted)."""

    def __init__(self, store: ValidatorStore, crawler: Crawler) -> None:
        self.store = store
        self.stats = crawler.stats

    @classmethod
    def from_crawler(cls, crawler: Crawler) -> Self:
        import redis

        client = redis.Redis.from_url(crawler.settings.get("REDIS_URL"))
        return cls(ValidatorStore(client), crawler)

    def process_request(self, request: Request, spider: Spider) -> None:
        if not request.meta.get("conditional"):
            return
        validators = self.store.get(request.url)
        if etag := validators.get("etag"):
            request.headers["If-None-Match"] = etag
        if last_modified := validators.get("last_modified"):
            request.headers["If-Modified-Since"] = last_modified

    def process_response(self, request: Request, response: Response, spider: Spider) -> Response:
        if not request.meta.get("conditional"):
            return response
        if response.status == 304:
            self.stats.inc_value("conditional/not_modified")
            raise IgnoreRequest(f"not modified: {request.url}")
        if response.status == 200:
            self.stats.inc_value("conditional/modified")
            etag = response.headers.get("ETag")
            last_modified = response.headers.get("Last-Modified")
            self.store.put(
                request.url,
                etag.decode() if etag else None,
                last_modified.decode() if last_modified else None,
            )
        return response
