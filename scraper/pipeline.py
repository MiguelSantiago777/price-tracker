"""
scraper/pipeline.py
───────────────────
Orquestrador de scraping. Coordena coleta de todos os produtos ativos,
persiste os preços e engatilha a análise de anomalias.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import Type

from loguru import logger

from config.settings import settings
from database.connection import get_session
from database.models import AlertType
from database.repository import (
    AlertRepository,
    PriceRepository,
    ProductRepository,
    ScrapingJobRepository,
    StoreRepository,
)
from scraper.base_scraper import BaseScraper, ScrapedProduct
from scraper.amazon_scraper import AmazonScraper
from scraper.mercadolivre_scraper import MercadoLivreScraper

# Mapa: scraper_class (string no DB) → classe Python
SCRAPER_REGISTRY: dict[str, Type[BaseScraper]] = {
    "AmazonScraper": AmazonScraper,
    "MercadoLivreScraper": MercadoLivreScraper,
}


async def run_scraping_pipeline(store_id: int | None = None) -> dict:
    """
    Pipeline principal de coleta.

    1. Carrega produtos ativos do banco
    2. Para cada loja, instancia o scraper correto
    3. Coleta preços em paralelo
    4. Persiste no banco
    5. Dispara análise de anomalias
    6. Retorna sumário da execução
    """
    start_time = time.time()
    total_success = 0
    total_failed = 0
    errors: list[str] = []

    with get_session() as session:
        job_repo = ScrapingJobRepository(session)
        job = job_repo.create(store_id=store_id)
        job_id = job.id

    logger.info(f"=== Iniciando pipeline de scraping (job #{job_id}) ===")

    with get_session() as session:
        store_repo = StoreRepository(session)
        product_repo = ProductRepository(session)

        stores = store_repo.get_all_active()
        if store_id:
            stores = [s for s in stores if s.id == store_id]

        if not stores:
            logger.warning("Nenhuma loja ativa encontrada.")

        for store in stores:
            scraper_cls = SCRAPER_REGISTRY.get(store.scraper_class)
            if not scraper_cls:
                logger.error(f"Scraper não encontrado: {store.scraper_class}")
                continue

            products = product_repo.get_all_active(store_id=store.id)
            if not products:
                logger.info(f"[{store.name}] Sem produtos ativos.")
                continue

            logger.info(f"[{store.name}] {len(products)} produtos para coletar...")

            async with scraper_cls() as scraper:
                urls = [p.url for p in products]
                results = await scraper.fetch_many(urls)

            # Persiste resultados
            with get_session() as inner_session:
                price_repo = PriceRepository(inner_session)
                alert_repo = AlertRepository(inner_session)
                prod_repo = ProductRepository(inner_session)

                for product, result in zip(products, results):
                    if result is None:
                        total_failed += 1
                        errors.append(f"[{store.name}] Falha: {product.url}")
                        continue

                    # Salva preço
                    price_repo.add(
                        product_id=product.id,
                        price=result.price,
                        original_price=result.original_price,
                        discount_pct=result.discount_pct,
                        in_stock=result.in_stock,
                        seller=result.seller,
                        installments=result.installments,
                    )
                    total_success += 1

                    # Dispara detecção de anomalias inline
                    await _check_anomalies(
                        session=inner_session,
                        product_id=product.id,
                        product_name=product.name,
                        result=result,
                        price_repo=price_repo,
                        alert_repo=alert_repo,
                    )

    # Finaliza job
    elapsed = time.time() - start_time
    status = "success" if total_failed == 0 else ("partial" if total_success > 0 else "failed")

    with get_session() as session:
        job_repo = ScrapingJobRepository(session)
        job_repo.finish(
            job_id=job_id,
            status=status,
            success=total_success,
            failed=total_failed,
            error_log="\n".join(errors),
        )

    summary = {
        "job_id": job_id,
        "status": status,
        "duration_seconds": round(elapsed, 2),
        "products_success": total_success,
        "products_failed": total_failed,
        "errors": errors,
    }
    logger.info(f"=== Pipeline concluído: {summary} ===")
    return summary


async def _check_anomalies(
    session,
    product_id: int,
    product_name: str,
    result: ScrapedProduct,
    price_repo: PriceRepository,
    alert_repo: AlertRepository,
) -> None:
    """Verifica condições de alerta para o preço recém coletado."""
    from analytics.anomaly_detector import AnomalyDetector

    current_price = result.price

    # Preço mínimo histórico (90 dias)
    min_90d = price_repo.get_min_price(product_id, days=90)
    min_ever = price_repo.get_min_price(product_id)
    avg_30d = price_repo.get_avg_price(product_id, days=30)

    if min_ever is None:
        return  # Primeiro registro, sem histórico para comparar

    # ── Mínimo histórico ──────────────────────────────────────────────────
    if (
        settings.alert_lowest_ever_enabled
        and current_price < (min_ever - 0.01)
        and not alert_repo.was_alerted_recently(product_id, AlertType.LOWEST_EVER, hours=48)
    ):
        alert_repo.create(
            product_id=product_id,
            alert_type=AlertType.LOWEST_EVER,
            title=f"🏆 Mínimo histórico: {product_name[:50]}",
            message=f"Preço atingiu mínimo histórico de R${current_price:.2f}! Antes era R${min_ever:.2f}.",
            previous_price=min_ever,
            current_price=current_price,
            change_pct=round((current_price - min_ever) / min_ever, 4),
        )

    if avg_30d is None:
        return

    change_pct = (current_price - avg_30d) / avg_30d

    # ── Queda de preço ────────────────────────────────────────────────────
    if (
        change_pct <= -settings.alert_price_drop_threshold
        and not alert_repo.was_alerted_recently(product_id, AlertType.PRICE_DROP)
    ):
        alert_repo.create(
            product_id=product_id,
            alert_type=AlertType.PRICE_DROP,
            title=f"📉 Queda de preço: {product_name[:50]}",
            message=(
                f"Preço caiu {abs(change_pct)*100:.1f}% vs média 30 dias. "
                f"Atual: R${current_price:.2f} | Média: R${avg_30d:.2f}"
            ),
            previous_price=avg_30d,
            current_price=current_price,
            change_pct=round(change_pct, 4),
        )

    # ── Alta de preço ─────────────────────────────────────────────────────
    elif (
        change_pct >= settings.alert_price_spike_threshold
        and not alert_repo.was_alerted_recently(product_id, AlertType.PRICE_SPIKE)
    ):
        alert_repo.create(
            product_id=product_id,
            alert_type=AlertType.PRICE_SPIKE,
            title=f"📈 Alta suspeita: {product_name[:50]}",
            message=(
                f"Preço subiu {change_pct*100:.1f}% vs média 30 dias. "
                f"Atual: R${current_price:.2f} | Média: R${avg_30d:.2f}"
            ),
            previous_price=avg_30d,
            current_price=current_price,
            change_pct=round(change_pct, 4),
        )

    # ── Falsa promoção ────────────────────────────────────────────────────
    if result.original_price and result.original_price > result.price:
        detector = AnomalyDetector()
        fake_promo = detector.detect_fake_promotion(
            current_price=result.price,
            claimed_original=result.original_price,
            claimed_discount_pct=result.discount_pct,
            min_price_90d=min_90d,
            avg_price_30d=avg_30d,
        )
        if (
            fake_promo["is_fake"]
            and fake_promo["confidence"] >= settings.alert_fake_promo_confidence
            and not alert_repo.was_alerted_recently(product_id, AlertType.FAKE_PROMOTION, hours=72)
        ):
            alert_repo.create(
                product_id=product_id,
                alert_type=AlertType.FAKE_PROMOTION,
                title=f"⚠️ Falsa promoção detectada: {product_name[:50]}",
                message=fake_promo["reason"],
                previous_price=result.original_price,
                current_price=result.price,
                change_pct=round((result.price - result.original_price) / result.original_price, 4),
                confidence=fake_promo["confidence"],
                metadata_json=str(fake_promo),
            )
