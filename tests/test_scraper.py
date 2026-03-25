"""
tests/test_scraper.py
──────────────────────
Testes para o parser de preços e lógica do ScrapedProduct.
Não requerem browser — testam apenas a camada de parsing.
"""

import pytest
from scraper.base_scraper import ScrapedProduct


class TestScrapedProductParsing:
    """Testa a normalização de preços brasileiros."""

    def test_parse_simple_price(self):
        p = ScrapedProduct(url="http://x.com", name="Produto", price="R$ 99,90")
        assert p.price == pytest.approx(99.90)

    def test_parse_price_with_thousands(self):
        p = ScrapedProduct(url="http://x.com", name="Produto", price="R$ 1.299,99")
        assert p.price == pytest.approx(1299.99)

    def test_parse_price_float_passthrough(self):
        p = ScrapedProduct(url="http://x.com", name="Produto", price=199.99)
        assert p.price == pytest.approx(199.99)

    def test_parse_original_price_string(self):
        p = ScrapedProduct(
            url="http://x.com",
            name="Produto",
            price="R$ 89,90",
            original_price="R$ 129,90",
        )
        assert p.original_price == pytest.approx(129.90)
        assert p.price < p.original_price

    def test_parse_price_no_currency_symbol(self):
        p = ScrapedProduct(url="http://x.com", name="P", price="1.500,00")
        assert p.price == pytest.approx(1500.0)

    def test_parse_invalid_price_returns_zero(self):
        p = ScrapedProduct(url="http://x.com", name="P", price="indisponível")
        assert p.price == 0.0

    def test_default_values(self):
        p = ScrapedProduct(url="http://x.com", name="P", price=10.0)
        assert p.in_stock is True
        assert p.original_price is None
        assert p.discount_pct is None
        assert p.seller is None
        assert p.extra == {}

    def test_price_parse_static_method(self):
        assert ScrapedProduct._parse_price("R$ 2.500,00") == pytest.approx(2500.0)
        assert ScrapedProduct._parse_price("49,90") == pytest.approx(49.90)
        assert ScrapedProduct._parse_price("100") == pytest.approx(100.0)
