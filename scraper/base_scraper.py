"""
scraper/base_scraper.py
───────────────────────
Classe base para todos os scrapers. Usa Playwright em modo headless
com rotação de User-Agent, retry automático e rate limiting.
"""

from __future__ import annotations

import asyncio
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional

from loguru import logger
from tenacity import retry, stop_after_attempt, wait_exponential

from config.settings import settings


@dataclass
class ScrapedProduct:
    """Resultado de uma coleta de preço."""
    url: str
    name: str
    price: float
    original_price: Optional[float] = None
    discount_pct: Optional[float] = None
    in_stock: bool = True
    seller: Optional[str] = None
    installments: Optional[str] = None
    image_url: Optional[str] = None
    external_id: Optional[str] = None
    category: Optional[str] = None
    brand: Optional[str] = None
    extra: dict = field(default_factory=dict)

    def __post_init__(self):
        # Normaliza preço (remove R$, pontos de milhar, troca vírgula)
        if isinstance(self.price, str):
            self.price = self._parse_price(self.price)
        if isinstance(self.original_price, str):
            self.original_price = self._parse_price(self.original_price)

    @staticmethod
    def _parse_price(value: str) -> float:
        """Converte string de preço brasileiro para float."""
        clean = value.replace("R$", "").replace(".", "").replace(",", ".").strip()
        try:
            return float(clean)
        except ValueError:
            return 0.0


USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
]


class BaseScraper(ABC):
    """
    Classe base com ciclo de vida gerenciado do Playwright.

    Subclasses devem implementar:
        - `store_name`: nome do e-commerce
        - `base_url`: URL base do e-commerce
        - `scrape_product(url)`: retorna ScrapedProduct
        - `search_products(query)`: retorna lista de URLs
    """

    store_name: str = ""
    base_url: str = ""

    def __init__(self):
        self._browser = None
        self._context = None
        self._playwright = None
        self._semaphore = asyncio.Semaphore(settings.scraper_concurrent_limit)

    # ── Lifecycle ──────────────────────────────────────────────────────────
    async def start(self) -> None:
        """Inicia o browser Playwright."""
        from playwright.async_api import async_playwright  # lazy import

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=settings.scraper_headless,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
            ],
        )
        logger.info(f"[{self.store_name}] Browser iniciado.")

    async def stop(self) -> None:
        """Fecha o browser e libera recursos."""
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info(f"[{self.store_name}] Browser encerrado.")

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, *args):
        await self.stop()

    # ── Página ────────────────────────────────────────────────────────────
    async def _new_page(self):
        """Cria nova página com User-Agent aleatório e anti-detecção."""
        ua = random.choice(USER_AGENTS) if settings.scraper_user_agent_rotate else USER_AGENTS[0]
        context = await self._browser.new_context(
            user_agent=ua,
            viewport={"width": 1366, "height": 768},
            locale="pt-BR",
            timezone_id="America/Sao_Paulo",
            extra_http_headers={
                "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            },
        )
        # Bloqueia recursos desnecessários para velocidade
        await context.route(
            "**/*.{png,jpg,jpeg,gif,svg,ico,woff,woff2,ttf}",
            lambda route: route.abort(),
        )
        page = await context.new_page()
        # Remove indicadores de automação
        await page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        return page, context

    async def _safe_goto(self, page, url: str) -> bool:
        """Navega para URL com timeout e tratamento de erro."""
        try:
            await page.goto(url, timeout=settings.scraper_timeout, wait_until="domcontentloaded")
            await self._random_delay()
            return True
        except Exception as e:
            logger.warning(f"[{self.store_name}] Falha ao acessar {url}: {e}")
            return False

    async def _random_delay(self) -> None:
        """Delay aleatório para simular comportamento humano."""
        delay = random.uniform(settings.scraper_delay_min, settings.scraper_delay_max)
        await asyncio.sleep(delay)

    # ── Interface pública ─────────────────────────────────────────────────
    @retry(
        stop=stop_after_attempt(settings.scraper_max_retries),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        reraise=True,
    )
    async def fetch_product(self, url: str) -> Optional[ScrapedProduct]:
        """Coleta um produto com retry automático."""
        async with self._semaphore:
            page, context = await self._new_page()
            try:
                ok = await self._safe_goto(page, url)
                if not ok:
                    return None
                result = await self.scrape_product(page, url)
                logger.info(f"[{self.store_name}] ✓ {result.name[:60]} → R${result.price:.2f}")
                return result
            except Exception as e:
                logger.error(f"[{self.store_name}] Erro ao coletar {url}: {e}")
                raise
            finally:
                await context.close()

    async def fetch_many(self, urls: list[str]) -> list[Optional[ScrapedProduct]]:
        """Coleta múltiplos produtos em paralelo (respeitando semáforo)."""
        tasks = [self.fetch_product(url) for url in urls]
        return await asyncio.gather(*tasks, return_exceptions=False)

    # ── Métodos abstratos ─────────────────────────────────────────────────
    @abstractmethod
    async def scrape_product(self, page, url: str) -> ScrapedProduct:
        """Extrai dados do produto da página já carregada."""
        ...

    @abstractmethod
    async def search_products(self, query: str, max_results: int = 20) -> list[str]:
        """Busca produtos e retorna lista de URLs."""
        ...
