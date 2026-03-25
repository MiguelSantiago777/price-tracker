"""
scraper/amazon_scraper.py
─────────────────────────
Scraper concreto para Amazon Brasil.
"""

from __future__ import annotations

import re
from typing import Optional

from loguru import logger

from scraper.base_scraper import BaseScraper, ScrapedProduct


class AmazonScraper(BaseScraper):
    store_name = "Amazon Brasil"
    base_url = "https://www.amazon.com.br"

    async def scrape_product(self, page, url: str) -> ScrapedProduct:
        # ── Nome ──────────────────────────────────────────────────────────
        name = await self._get_text(page, "#productTitle")

        # ── Preço (múltiplos seletores pois a Amazon muda com frequência) ──
        price_selectors = [
            ".a-price .a-offscreen",
            "#priceblock_ourprice",
            "#priceblock_dealprice",
            ".apexPriceToPay .a-offscreen",
            "#corePrice_feature_div .a-offscreen",
        ]
        price_str = ""
        for sel in price_selectors:
            price_str = await self._get_text(page, sel)
            if price_str:
                break

        # ── Preço original ────────────────────────────────────────────────
        original_price: Optional[float] = None
        orig_el = await page.query_selector(".a-price.a-text-price .a-offscreen")
        if orig_el:
            orig_txt = await orig_el.inner_text()
            if orig_txt:
                original_price = ScrapedProduct._parse_price(orig_txt)

        # ── Desconto ──────────────────────────────────────────────────────
        discount_pct: Optional[float] = None
        sav_el = await page.query_selector("#savingsPercentage")
        if not sav_el:
            sav_el = await page.query_selector(".savingsPercentage")
        if sav_el:
            sav_txt = await sav_el.inner_text()
            match = re.search(r"(\d+)%", sav_txt)
            if match:
                discount_pct = float(match.group(1)) / 100

        # ── Estoque ───────────────────────────────────────────────────────
        in_stock = True
        stock_el = await page.query_selector("#availability")
        if stock_el:
            stock_txt = (await stock_el.inner_text()).lower()
            in_stock = "disponível" in stock_txt or "em estoque" in stock_txt or "in stock" in stock_txt

        # ── Vendedor ──────────────────────────────────────────────────────
        seller: Optional[str] = None
        seller_el = await page.query_selector("#merchant-info a, #sellerProfileTriggerId")
        if seller_el:
            seller = (await seller_el.inner_text()).strip()

        # ── Parcelamento ──────────────────────────────────────────────────
        installments: Optional[str] = None
        inst_el = await page.query_selector("#installmentCalculator_feature_div")
        if inst_el:
            installments = (await inst_el.inner_text()).strip()[:100]

        # ── Imagem ────────────────────────────────────────────────────────
        image_url: Optional[str] = None
        img_el = await page.query_selector("#landingImage, #imgTagWrapperId img")
        if img_el:
            image_url = await img_el.get_attribute("src")

        # ── ASIN ──────────────────────────────────────────────────────────
        external_id: Optional[str] = None
        asin_match = re.search(r"/dp/([A-Z0-9]{10})", url)
        if asin_match:
            external_id = asin_match.group(1)

        # ── Categoria / Marca ─────────────────────────────────────────────
        brand: Optional[str] = None
        brand_el = await page.query_selector("#bylineInfo")
        if brand_el:
            brand = (await brand_el.inner_text()).replace("Marca:", "").replace("Visite a loja", "").strip()

        return ScrapedProduct(
            url=url,
            name=name,
            price=price_str,
            original_price=original_price,
            discount_pct=discount_pct,
            in_stock=in_stock,
            seller=seller or "Amazon",
            installments=installments,
            image_url=image_url,
            external_id=external_id,
            brand=brand,
        )

    async def search_products(self, query: str, max_results: int = 20) -> list[str]:
        """Busca na Amazon e retorna URLs."""
        search_url = f"{self.base_url}/s?k={query.replace(' ', '+')}&language=pt_BR"
        urls = []
        page, context = await self._new_page()
        try:
            await self._safe_goto(page, search_url)
            items = await page.query_selector_all(
                "[data-component-type='s-search-result'] h2 a.a-link-normal"
            )
            for item in items[:max_results]:
                href = await item.get_attribute("href")
                if href:
                    if href.startswith("/"):
                        href = self.base_url + href
                    if "/dp/" in href:
                        urls.append(href.split("?")[0])
        except Exception as e:
            logger.error(f"[Amazon] Erro na busca por '{query}': {e}")
        finally:
            await context.close()
        return urls

    async def _get_text(self, page, selector: str) -> str:
        el = await page.query_selector(selector)
        if el:
            return (await el.inner_text()).strip()
        return ""
