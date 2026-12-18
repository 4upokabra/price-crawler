"""Pure parsing functions on HTML text (selectolax): no Scrapy, no network,
tested on saved pages in tests/fixtures."""

import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import urljoin

from selectolax.parser import HTMLParser, Node

CURRENCY_SIGNS = {"£": "GBP", "$": "USD", "€": "EUR", "₽": "RUB"}
RATING_WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}


@dataclass(frozen=True)
class Product:
    source: str
    external_id: str
    url: str
    title: str
    price: Decimal
    currency: str
    in_stock: int | None = None
    rating: int | None = None
    category: str | None = None


def parse_price(text: str) -> tuple[Decimal, str]:
    """'£51.77' -> (Decimal('51.77'), 'GBP'); '$1,299.00' -> (1299.00, 'USD')."""
    text = text.strip()
    currency = next((code for sign, code in CURRENCY_SIGNS.items() if sign in text), "")
    number = re.sub(r"[^\d.]", "", text.replace(",", ""))
    try:
        return Decimal(number).quantize(Decimal("0.01")), currency
    except InvalidOperation as exc:
        raise ValueError(f"not a price: {text!r}") from exc


def parse_availability(text: str) -> int:
    """'In stock (22 available)' -> 22, 'In stock' -> 1, 'Out of stock' -> 0."""
    if "out of stock" in text.lower():
        return 0
    match = re.search(r"(\d+)\s+available", text)
    return int(match.group(1)) if match else 1


def _text(tree: HTMLParser | Node, selector: str) -> str:
    node = tree.css_first(selector)
    return node.text(strip=True) if node else ""


# --- books.toscrape.com (static HTML) ---


def books_list(html: str, url: str) -> tuple[list[str], str | None]:
    """Product URLs on a catalogue page and the next page URL."""
    tree = HTMLParser(html)
    products = [urljoin(url, a.attributes["href"] or "") for a in tree.css("article.product_pod h3 a")]
    next_link = tree.css_first("li.next a")
    return products, urljoin(url, next_link.attributes["href"] or "") if next_link else None


def books_detail(html: str, url: str) -> Product:
    tree = HTMLParser(html)
    table = {
        row.css_first("th").text(strip=True): row.css_first("td").text(strip=True)
        for row in tree.css("table.table-striped tr")
    }
    price, currency = parse_price(_text(tree, ".product_main .price_color"))
    rating_node = tree.css_first(".product_main .star-rating")
    rating_class = (rating_node.attributes.get("class") or "").split() if rating_node else []
    crumbs = [li.text(strip=True) for li in tree.css("ul.breadcrumb li")]
    return Product(
        source="books",
        external_id=table["UPC"],
        url=url,
        title=_text(tree, ".product_main h1"),
        price=price,
        currency=currency,
        in_stock=parse_availability(_text(tree, ".product_main .availability")),
        rating=next((RATING_WORDS[c] for c in rating_class if c in RATING_WORDS), None),
        category=crumbs[2] if len(crumbs) > 2 else None,
    )


# --- webscraper.io e-commerce test site (cards rendered by JS) ---


def laptop_cards(html: str, base_url: str) -> list[Product]:
    """Product cards as the browser renders them (same markup as the static variant)."""
    tree = HTMLParser(html)
    out = []
    for card in tree.css(".thumbnail"):
        link = card.css_first("a.title")
        if link is None:
            continue
        href = link.attributes.get("href") or ""
        price, currency = parse_price(_text(card, ".price"))
        rating = card.css_first("[data-rating]")
        out.append(
            Product(
                source="webscraper",
                external_id=href.rstrip("/").rsplit("/", 1)[-1],
                url=urljoin(base_url, href),
                title=(link.attributes.get("title") or link.text(strip=True)).strip(),
                price=price,
                currency=currency or "USD",
                rating=int(rating.attributes["data-rating"] or 0) if rating else None,
                category="Laptops",
            )
        )
    return out


def laptop_json(html: str, base_url: str) -> list[Product]:
    """The same catalogue from the JSON the page embeds for its own script:
    no browser needed (see the README: when a headless browser is worth it)."""
    node = HTMLParser(html).css_first("[data-items]")
    if node is None:
        return []
    items = json.loads(node.attributes["data-items"] or "[]")
    return [
        Product(
            source="webscraper",
            external_id=str(item["id"]),
            url=urljoin(base_url, f"/test-sites/e-commerce/ajax/product/{item['id']}"),
            title=item["title"],
            price=Decimal(str(item["price"])).quantize(Decimal("0.01")),
            currency="USD",
            category="Laptops",
        )
        for item in items
    ]


# --- demo shop (local, prices change over time) ---


def demoshop_list(html: str, url: str) -> tuple[list[str], str | None]:
    tree = HTMLParser(html)
    products = [urljoin(url, a.attributes["href"] or "") for a in tree.css("a.product")]
    next_link = tree.css_first("a.next")
    return products, urljoin(url, next_link.attributes["href"] or "") if next_link else None


def demoshop_detail(html: str, url: str) -> Product:
    tree = HTMLParser(html)
    node = tree.css_first("[data-sku]")
    if node is None:
        raise ValueError(f"no product on {url}")
    price, currency = parse_price(_text(tree, ".price"))
    return Product(
        source="demoshop",
        external_id=node.attributes["data-sku"] or "",
        url=url,
        title=_text(tree, "h1"),
        price=price,
        currency=currency,
        in_stock=parse_availability(_text(tree, ".stock")),
        category=_text(tree, ".category") or None,
    )
