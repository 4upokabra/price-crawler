import scrapy


class ProductItem(scrapy.Item):
    source = scrapy.Field()
    external_id = scrapy.Field()
    url = scrapy.Field()
    title = scrapy.Field()
    price = scrapy.Field()
    currency = scrapy.Field()
    in_stock = scrapy.Field()
    rating = scrapy.Field()
    category = scrapy.Field()

    @classmethod
    def from_product(cls, product: object) -> "ProductItem":
        return cls(**{k: getattr(product, k) for k in cls.fields})
