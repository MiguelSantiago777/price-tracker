"""
scraper/mercadolivre_scraper.py
───────────────────────────────
Scraper concreto para Mercado Livre Brasil.
Extrai preço, preço original, parcelamento e estoque.
"""

from __future__ import annotations

import re
from typing import Optional

from loguru import logger

from scraper.base_scraper import BaseScraper, ScrapedProduct


class MercadoLivreScraper(BaseScraper):
    store_name = "Mercado Livre"
    base_url = "https://www.mercadolivre.com.br"

    async def scrape_product(self, page, url: str) -> ScrapedProduct:
        # ── Nome ──────────────────────────────────────────────────────────
        name = await self._get_text(page, "h1.ui-pdp-title")
        if not name:
            name = await page.title()

        # ── Preço atual ───────────────────────────────────────────────────
        price_int = await self._get_text(page, ".andes-money-amount__fraction")
        price_dec = await self._get_text(page, ".andes-money-amount__cents")
        price_str = f"{price_int},{price_dec or '00'}"

        # ── Preço original (riscado) ───────────────────────────────────────
        original_price: Optional[float] = None
        orig_el = await page.query_selector(".ui-pdp-price__original-value .andes-money-amount__fraction")
        if orig_el:
            orig_int = await orig_el.inner_text()
            orig_dec_el = await page.query_selector(".ui-pdp-price__original-value .andes-money-amount__cents")
            orig_dec = await orig_dec_el.inner_text() if orig_dec_el else "00"
            original_price = ScrapedProduct._parse_price(f"{orig_int},{orig_dec}")

        # ── Desconto ──────────────────────────────────────────────────────
        discount_pct: Optional[float] = None
        disc_el = await page.query_selector(".ui-pdp-price__subtitle")
        if disc_el:
            disc_text = await disc_el.inner_text()
            match = re.search(r"(\d+)%", disc_text)
            if match:
                discount_pct = float(match.group(1)) / 100

        # ── Parcelamento ──────────────────────────────────────────────────
        installments: Optional[str] = None
        inst_el = await page.query_selector(".ui-pdp-payment--md")
        if inst_el:
            installments = (await inst_el.inner_text()).strip()

        # ── Estoque ───────────────────────────────────────────────────────
        in_stock = True
        no_stock_el = await page.query_selector(".ui-pdp-buybox__quantity--unavailable")
        if no_stock_el:
            in_stock = False

        # ── Vendedor ──────────────────────────────────────────────────────
        seller: Optional[str] = None
        seller_el = await page.query_selector(".ui-seller-data-header__title")
        if seller_el:
            seller = (await seller_el.inner_text()).strip()

        # ── Imagem ────────────────────────────────────────────────────────
        image_url: Optional[str] = None
        img_el = await page.query_selector(".ui-pdp-gallery__figure img")
        if img_el:
            image_url = await img_el.get_attribute("data-zoom") or await img_el.get_attribute("src")

        # ── ID externo ────────────────────────────────────────────────────
        external_id: Optional[str] = None
        match = re.search(r"/([A-Z]{2,3}\d+)(?:\?|$)", url)
        if match:
            external_id = match.group(1)

        return ScrapedProduct(
            url=url,
            name=name,
            price=price_str,
            original_price=original_price,
            discount_pct=discount_pct,
            in_stock=in_stock,
            seller=seller,
            installments=installments,
            image_url=image_url,
            external_id=external_id,
        )

    async def search_products(self, query: str, max_results: int = 20) -> list[str]:
        """Busca produtos no ML e retorna URLs dos resultados."""
        search_url = f"{self.base_url}/search?q={query.replace(' ', '+')}"
        urls = []
        page, context = await self._new_page()
        try:
            await self._safe_goto(page, search_url)
            items = await page.query_selector_all(".ui-search-item__group__element a.ui-search-link")
            for item in items[:max_results]:
                href = await item.get_attribute("href")
                if href and href.startswith("http"):
                    # Remove parâmetros de tracking
                    clean_url = href.split("?")[0] + "#item_id=" + (href.split("MLB")[1].split("-")[0] if "MLB" in href else "")
                    urls.append(href)
        except Exception as e:
            logger.error(f"[ML] Erro na busca por '{query}': {e}")
        finally:
            await context.close()
        return urls

    async def _get_text(self, page, selector: str) -> str:
        """Extrai texto de um seletor CSS com fallback vazio."""
        el = await page.query_selector(selector)
        if el:
            return (await el.inner_text()).strip()
        return ""
