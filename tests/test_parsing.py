from decimal import Decimal
from pathlib import Path

import pytest

from crawler.parsing import (
    books_detail,
    books_list,
    laptop_cards,
    laptop_json,
    parse_availability,
    parse_price,
)

FIXTURES = Path(__file__).parent / "fixtures"


def page(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("text", "price", "currency"),
    [
        ("£51.77", "51.77", "GBP"),
        ("$1,299.00", "1299.00", "USD"),
        (" €5 ", "5.00", "EUR"),
        ("12", "12.00", ""),
    ],
)
def test_parse_price(text: str, price: str, currency: str) -> None:
    assert parse_price(text) == (Decimal(price), currency)


def test_parse_price_rejects_garbage() -> None:
    with pytest.raises(ValueError, match="not a price"):
        parse_price("call us")


@pytest.mark.parametrize(
    ("text", "count"), [("In stock (22 available)", 22), ("In stock", 1), ("Out of stock", 0)]
)
def test_parse_availability(text: str, count: int) -> None:
    assert parse_availability(text) == count


def test_books_catalogue_page() -> None:
    products, next_page = books_list(
        page("books_list_page1.html"), "https://books.toscrape.com/catalogue/page-1.html"
    )
    assert len(products) == 20
    assert products[0] == "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    assert next_page == "https://books.toscrape.com/catalogue/page-2.html"


def test_books_last_page_has_no_next() -> None:
    _, next_page = books_list(
        page("books_list_last.html"), "https://books.toscrape.com/catalogue/page-50.html"
    )
    assert next_page is None


def test_books_detail() -> None:
    url = "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    product = books_detail(page("books_detail.html"), url)
    assert product.external_id == "a897fe39b1053632"
    assert product.title == "A Light in the Attic"
    assert (product.price, product.currency) == (Decimal("51.77"), "GBP")
    assert product.in_stock == 22
    assert product.rating == 3
    assert product.category == "Poetry"


def test_laptop_cards_as_rendered() -> None:
    # the static variant of the site has the same card markup the browser renders
    cards = laptop_cards(
        page("laptops_static.html"), "https://webscraper.io/test-sites/e-commerce/static/computers/laptops"
    )
    assert len(cards) == 6
    first = cards[0]
    assert first.title == "Packard 255 G2"
    assert (first.price, first.currency) == (Decimal("416.99"), "USD")
    assert first.external_id == "31"
    assert first.rating == 2


def test_laptop_json_has_the_whole_catalogue() -> None:
    items = laptop_json(
        page("laptops_ajax.html"), "https://webscraper.io/test-sites/e-commerce/ajax/computers/laptops"
    )
    assert len(items) == 117  # the page says "117 items"
    assert items[0].title == "Asus VivoBook X441NA-GA190"
    assert items[0].price == Decimal("295.99")
    assert len({i.external_id for i in items}) == 117
