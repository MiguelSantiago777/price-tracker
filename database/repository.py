"""
database/repository.py
──────────────────────
Camada de repositório: abstrai todas as operações de leitura/escrita
no banco. Mantém a lógica de negócio separada do ORM.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

import pandas as pd
from loguru import logger
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from database.models import Alert, AlertStatus, AlertType, PriceRecord, Product, ScrapingJob, Store


# ─────────────────────────────────────────────────────────────────────────────
class StoreRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_all_active(self) -> list[Store]:
        return list(self.session.scalars(select(Store).where(Store.is_active.is_(True))))

    def get_by_url(self, base_url: str) -> Optional[Store]:
        return self.session.scalar(select(Store).where(Store.base_url == base_url))

    def create(self, name: str, base_url: str, scraper_class: str) -> Store:
        store = Store(name=name, base_url=base_url, scraper_class=scraper_class)
        self.session.add(store)
        self.session.flush()
        return store


# ─────────────────────────────────────────────────────────────────────────────
class ProductRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_all_active(self, store_id: Optional[int] = None) -> list[Product]:
        q = select(Product).where(Product.is_active.is_(True))
        if store_id:
            q = q.where(Product.store_id == store_id)
        return list(self.session.scalars(q))

    def get_by_url(self, url: str) -> Optional[Product]:
        return self.session.scalar(select(Product).where(Product.url == url))

    def get_by_id(self, product_id: int) -> Optional[Product]:
        return self.session.get(Product, product_id)

    def create_or_update(self, store_id: int, url: str, name: str, **kwargs) -> Product:
        product = self.get_by_url(url)
        if product:
            product.name = name
            for k, v in kwargs.items():
                if hasattr(product, k):
                    setattr(product, k, v)
        else:
            product = Product(store_id=store_id, url=url, name=name, **kwargs)
            self.session.add(product)
        self.session.flush()
        return product

    def get_price_history_df(self, product_id: int, days: int = 90) -> pd.DataFrame:
        """Retorna histórico de preços como DataFrame para análise."""
        since = datetime.utcnow() - timedelta(days=days)
        records = self.session.scalars(
            select(PriceRecord)
            .where(PriceRecord.product_id == product_id)
            .where(PriceRecord.scraped_at >= since)
            .order_by(PriceRecord.scraped_at)
        )
        rows = [
            {
                "scraped_at": r.scraped_at,
                "price": r.price,
                "original_price": r.original_price,
                "discount_pct": r.discount_pct,
                "in_stock": r.in_stock,
            }
            for r in records
        ]
        df = pd.DataFrame(rows)
        if not df.empty:
            df["scraped_at"] = pd.to_datetime(df["scraped_at"])
            df = df.set_index("scraped_at")
        return df

    def get_latest_price(self, product_id: int) -> Optional[PriceRecord]:
        return self.session.scalar(
            select(PriceRecord)
            .where(PriceRecord.product_id == product_id)
            .order_by(PriceRecord.scraped_at.desc())
            .limit(1)
        )


# ─────────────────────────────────────────────────────────────────────────────
class PriceRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, product_id: int, price: float, **kwargs) -> PriceRecord:
        record = PriceRecord(product_id=product_id, price=price, **kwargs)
        self.session.add(record)
        self.session.flush()
        logger.debug(f"Preço registrado: product_id={product_id} price={price:.2f}")
        return record

    def get_min_price(self, product_id: int, days: Optional[int] = None) -> Optional[float]:
        q = select(func.min(PriceRecord.price)).where(PriceRecord.product_id == product_id)
        if days:
            since = datetime.utcnow() - timedelta(days=days)
            q = q.where(PriceRecord.scraped_at >= since)
        return self.session.scalar(q)

    def get_max_price(self, product_id: int, days: Optional[int] = None) -> Optional[float]:
        q = select(func.max(PriceRecord.price)).where(PriceRecord.product_id == product_id)
        if days:
            since = datetime.utcnow() - timedelta(days=days)
            q = q.where(PriceRecord.scraped_at >= since)
        return self.session.scalar(q)

    def get_avg_price(self, product_id: int, days: int = 30) -> Optional[float]:
        since = datetime.utcnow() - timedelta(days=days)
        return self.session.scalar(
            select(func.avg(PriceRecord.price))
            .where(PriceRecord.product_id == product_id)
            .where(PriceRecord.scraped_at >= since)
        )

    def count_records(self, product_id: int) -> int:
        return self.session.scalar(
            select(func.count()).where(PriceRecord.product_id == product_id)
        ) or 0


# ─────────────────────────────────────────────────────────────────────────────
class AlertRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(self, product_id: int, alert_type: AlertType, title: str, message: str, **kwargs) -> Alert:
        alert = Alert(
            product_id=product_id,
            alert_type=alert_type,
            title=title,
            message=message,
            **kwargs,
        )
        self.session.add(alert)
        self.session.flush()
        return alert

    def get_pending(self) -> list[Alert]:
        return list(
            self.session.scalars(
                select(Alert)
                .where(Alert.status == AlertStatus.PENDING)
                .order_by(Alert.created_at)
            )
        )

    def mark_sent(self, alert_id: int) -> None:
        self.session.execute(
            update(Alert)
            .where(Alert.id == alert_id)
            .values(status=AlertStatus.SENT, sent_at=datetime.utcnow())
        )

    def mark_failed(self, alert_id: int) -> None:
        self.session.execute(
            update(Alert).where(Alert.id == alert_id).values(status=AlertStatus.FAILED)
        )

    def was_alerted_recently(self, product_id: int, alert_type: AlertType, hours: int = 24) -> bool:
        """Evita alertas duplicados na janela de tempo."""
        since = datetime.utcnow() - timedelta(hours=hours)
        count = self.session.scalar(
            select(func.count())
            .where(Alert.product_id == product_id)
            .where(Alert.alert_type == alert_type)
            .where(Alert.created_at >= since)
            .where(Alert.status != AlertStatus.FAILED)
        )
        return (count or 0) > 0


# ─────────────────────────────────────────────────────────────────────────────
class ScrapingJobRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(self, store_id: Optional[int] = None) -> ScrapingJob:
        job = ScrapingJob(store_id=store_id)
        self.session.add(job)
        self.session.flush()
        return job

    def finish(self, job_id: int, status: str, success: int, failed: int, error_log: str = "") -> None:
        job = self.session.get(ScrapingJob, job_id)
        if job:
            job.finished_at = datetime.utcnow()
            job.status = status
            job.products_success = success
            job.products_failed = failed
            job.error_log = error_log
            if job.started_at:
                job.duration_seconds = (job.finished_at - job.started_at).total_seconds()
