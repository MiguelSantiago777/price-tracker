"""
database/models.py
──────────────────
Modelos ORM (SQLAlchemy 2.0) para persistência de produtos, preços,
alertas e jobs de scraping.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# ─────────────────────────────────────────────────────────────────────────────
class Store(Base):
    """E-commerce monitorado."""

    __tablename__ = "stores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    scraper_class: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    products: Mapped[list["Product"]] = relationship(back_populates="store")

    def __repr__(self) -> str:
        return f"<Store name={self.name}>"


# ─────────────────────────────────────────────────────────────────────────────
class Product(Base):
    """Produto monitorado em um e-commerce."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), nullable=False)
    external_id: Mapped[Optional[str]] = mapped_column(String(200))  # ID no e-commerce
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(200))
    brand: Mapped[Optional[str]] = mapped_column(String(200))
    image_url: Mapped[Optional[str]] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    store: Mapped["Store"] = relationship(back_populates="products")
    prices: Mapped[list["PriceRecord"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )
    alerts: Mapped[list["Alert"]] = relationship(back_populates="product")

    __table_args__ = (
        Index("ix_products_store_url", "store_id", "url"),
        Index("ix_products_active", "is_active"),
    )

    def __repr__(self) -> str:
        return f"<Product id={self.id} name={self.name[:40]}>"


# ─────────────────────────────────────────────────────────────────────────────
class PriceRecord(Base):
    """Registro histórico de preço capturado em uma coleta."""

    __tablename__ = "price_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    original_price: Mapped[Optional[float]] = mapped_column(Float)  # Preço "riscado"
    discount_pct: Mapped[Optional[float]] = mapped_column(Float)    # % exibida no site
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True)
    seller: Mapped[Optional[str]] = mapped_column(String(200))
    installments: Mapped[Optional[str]] = mapped_column(String(100))
    scraped_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    product: Mapped["Product"] = relationship(back_populates="prices")

    __table_args__ = (
        Index("ix_price_records_product_scraped", "product_id", "scraped_at"),
        Index("ix_price_records_scraped_at", "scraped_at"),
    )

    def __repr__(self) -> str:
        return f"<PriceRecord product_id={self.product_id} price={self.price} at={self.scraped_at}>"


# ─────────────────────────────────────────────────────────────────────────────
class AlertType(str, enum.Enum):
    PRICE_DROP = "price_drop"
    PRICE_SPIKE = "price_spike"
    LOWEST_EVER = "lowest_ever"
    FAKE_PROMOTION = "fake_promotion"
    BACK_IN_STOCK = "back_in_stock"
    OUT_OF_STOCK = "out_of_stock"
    ANOMALY = "anomaly"


class AlertStatus(str, enum.Enum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    SUPPRESSED = "suppressed"


class Alert(Base):
    """Alerta gerado pelo sistema analítico."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    alert_type: Mapped[AlertType] = mapped_column(Enum(AlertType), nullable=False)
    status: Mapped[AlertStatus] = mapped_column(Enum(AlertStatus), default=AlertStatus.PENDING)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    previous_price: Mapped[Optional[float]] = mapped_column(Float)
    current_price: Mapped[Optional[float]] = mapped_column(Float)
    change_pct: Mapped[Optional[float]] = mapped_column(Float)
    confidence: Mapped[Optional[float]] = mapped_column(Float)  # Para falsas promoções
    metadata_json: Mapped[Optional[str]] = mapped_column(Text)  # JSON extra
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime)

    product: Mapped["Product"] = relationship(back_populates="alerts")

    __table_args__ = (
        Index("ix_alerts_status", "status"),
        Index("ix_alerts_type_created", "alert_type", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<Alert type={self.alert_type} product_id={self.product_id}>"


# ─────────────────────────────────────────────────────────────────────────────
class ScrapingJob(Base):
    """Log de execução de cada job de scraping."""

    __tablename__ = "scraping_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[Optional[int]] = mapped_column(ForeignKey("stores.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(50), default="running")  # running|success|partial|failed
    products_total: Mapped[int] = mapped_column(Integer, default=0)
    products_success: Mapped[int] = mapped_column(Integer, default=0)
    products_failed: Mapped[int] = mapped_column(Integer, default=0)
    error_log: Mapped[Optional[str]] = mapped_column(Text)
    duration_seconds: Mapped[Optional[float]] = mapped_column(Float)

    def __repr__(self) -> str:
        return f"<ScrapingJob id={self.id} status={self.status}>"
