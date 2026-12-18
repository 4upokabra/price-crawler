import fakeredis
import pytest
from scrapy import Request
from scrapy.exceptions import IgnoreRequest
from scrapy.http import HtmlResponse
from scrapy.utils.test import get_crawler

from crawler.middlewares import (
    USER_AGENTS,
    ConditionalGetMiddleware,
    ProxyPool,
    ProxyPoolMiddleware,
    RotatingUserAgentMiddleware,
    ValidatorStore,
)


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_pool_round_robin_and_bench() -> None:
    clock = Clock()
    pool = ProxyPool(["a", "b", "c"], max_failures=2, cooldown=10, clock=clock)
    assert [pool.pick() for _ in range(4)] == ["a", "b", "c", "a"]

    assert pool.failure("b") is False
    assert pool.failure("b") is True  # second failure in a row: benched
    assert [pool.pick() for _ in range(4)] == ["c", "a", "c", "a"]

    clock.now = 11  # cooldown over
    assert "b" in {pool.pick() for _ in range(3)}


def test_success_resets_failures() -> None:
    pool = ProxyPool(["a"], max_failures=2)
    pool.failure("a")
    pool.success("a")
    assert pool.failure("a") is False


def test_all_benched_uses_the_one_back_first() -> None:
    clock = Clock()
    pool = ProxyPool(["a", "b"], max_failures=1, cooldown=10, clock=clock)
    pool.failure("a")
    clock.now = 5
    pool.failure("b")
    assert pool.pick() == "a"


def make_proxy_mw(proxies: str) -> ProxyPoolMiddleware:
    crawler = get_crawler(settings_dict={"PROXY_LIST": proxies, "PROXY_MAX_FAILURES": 1})
    crawler.stats.open_spider()
    return ProxyPoolMiddleware.from_crawler(crawler)


def test_proxy_middleware_sets_proxy_and_benches_on_errors() -> None:
    mw = make_proxy_mw("http://p1:3128,http://p2:3128")
    request = Request("https://example.com")
    mw.process_request(request, None)
    assert request.meta["proxy"] == "http://p1:3128"

    mw.process_exception(request, ConnectionRefusedError(), None)  # p1 benched
    retry = request.replace()
    mw.process_request(retry, None)
    assert retry.meta["proxy"] == "http://p2:3128"  # the retry leaves through another exit

    blocked = HtmlResponse("https://example.com", status=403, request=retry)
    mw.process_response(retry, blocked, None)
    assert mw.stats.get_value("proxy/benched") == 2


def test_no_proxies_means_direct() -> None:
    mw = make_proxy_mw("")
    request = Request("https://example.com")
    mw.process_request(request, None)
    assert "proxy" not in request.meta


@pytest.mark.parametrize("rotate", [True, False])
def test_user_agent(rotate: bool) -> None:
    mw = RotatingUserAgentMiddleware(rotate, "price-crawler/0.1")
    request = Request("https://example.com")
    mw.process_request(request, None)
    ua = request.headers["User-Agent"].decode()
    assert (ua in USER_AGENTS) if rotate else ua == "price-crawler/0.1"


def make_conditional_mw() -> ConditionalGetMiddleware:
    crawler = get_crawler()
    crawler.stats.open_spider()
    return ConditionalGetMiddleware(ValidatorStore(fakeredis.FakeRedis()), crawler)


def test_conditional_get_round_trip() -> None:
    mw = make_conditional_mw()
    url = "https://books.toscrape.com/catalogue/x/index.html"

    first = Request(url, meta={"conditional": True})
    mw.process_request(first, None)
    assert b"If-None-Match" not in first.headers
    response = HtmlResponse(url, status=200, request=first, headers={"ETag": '"abc"', "Last-Modified": "Wed"})
    assert mw.process_response(first, response, None) is response

    second = Request(url, meta={"conditional": True})
    mw.process_request(second, None)
    assert second.headers["If-None-Match"] == b'"abc"'
    assert second.headers["If-Modified-Since"] == b"Wed"
    with pytest.raises(IgnoreRequest):
        mw.process_response(second, HtmlResponse(url, status=304, request=second), None)
    assert mw.stats.get_value("conditional/not_modified") == 1


def test_unmarked_requests_are_untouched() -> None:
    mw = make_conditional_mw()
    request = Request("https://books.toscrape.com/catalogue/page-1.html")
    mw.process_request(request, None)
    response = HtmlResponse(request.url, status=304, request=request)
    assert mw.process_response(request, response, None) is response
