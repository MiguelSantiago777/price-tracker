"""
api/main.py
────────────
API REST com FastAPI para consulta de dados, histórico de preços,
alertas e disparo manual de scraping.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import settings
from database.connection import get_db
from database.models import AlertType

app = FastAPI(
    title="PriceTracker API",
    description="API para monitoramento de preços em e-commerce",
    version="1.0.0",
    docs_url="/docs" if settings.api_docs_enabled else None,
    redoc_url="/redoc" if settings.api_docs_enabled else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─────────────────────────────────────────────────────────────────────────────
# Schemas Pydantic
# ─────────────────────────────────────────────────────────────────────────────

class ProductCreate(BaseModel):
    store_id: int
    url: str
    name: str
    category: Optional[str] = None
    brand: Optional[str] = None


class ProductResponse(BaseModel):
    id: int
    name: str
    url: str
    category: Optional[str]
    brand: Optional[str]
    is_active: bool


class PriceResponse(BaseModel):
    id: int
    price: float
    original_price: Optional[float]
    discount_pct: Optional[float]
    in_stock: bool
    seller: Optional[str]
    scraped_at: datetime


class AlertResponse(BaseModel):
    id: int
    alert_type: str
    status: str
    title: str
    message: str
    current_price: Optional[float]
    previous_price: Optional[float]
    change_pct: Optional[float]
    confidence: Optional[float]
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# Health Check
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/health", tags=["System"])
async def health_check():
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat(), "version": "1.0.0"}


# ─────────────────────────────────────────────────────────────────────────────
# Produtos
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/products", tags=["Produtos"])
async def list_products(
    store_id: Optional[int] = Query(None, description="Filtrar por loja"),
    active_only: bool = Query(True),
):
    """Lista todos os produtos monitorados."""
    from sqlalchemy import select
    from database.models import Product

    # Implementação simplificada — em produção usaria sessão async
    from database.connection import get_session
    from database.repository import ProductRepository

    with get_session() as session:
        repo = ProductRepository(session)
        products = repo.get_all_active(store_id=store_id)
        return [
            {
                "id": p.id,
                "name": p.name,
                "url": p.url,
                "category": p.category,
                "brand": p.brand,
                "store_id": p.store_id,
                "is_active": p.is_active,
            }
            for p in products
        ]


@app.post("/products", tags=["Produtos"], status_code=201)
async def add_product(payload: ProductCreate):
    """Adiciona um novo produto para monitoramento."""
    from database.connection import get_session
    from database.repository import ProductRepository

    with get_session() as session:
        repo = ProductRepository(session)
        existing = repo.get_by_url(payload.url)
        if existing:
            raise HTTPException(status_code=409, detail="URL já cadastrada.")
        product = repo.create_or_update(
            store_id=payload.store_id,
            url=payload.url,
            name=payload.name,
            category=payload.category,
            brand=payload.brand,
        )
        return {"id": product.id, "message": "Produto cadastrado com sucesso."}


@app.get("/products/{product_id}/prices", tags=["Preços"])
async def get_price_history(
    product_id: int,
    days: int = Query(30, ge=1, le=365, description="Quantidade de dias de histórico"),
):
    """Retorna o histórico de preços de um produto."""
    from database.connection import get_session
    from database.repository import ProductRepository, PriceRepository

    with get_session() as session:
        prod_repo = ProductRepository(session)
        product = prod_repo.get_by_id(product_id)
        if not product:
            raise HTTPException(status_code=404, detail="Produto não encontrado.")

        df = prod_repo.get_price_history_df(product_id, days=days)
        if df.empty:
            return {"product_id": product_id, "prices": []}

        price_repo = PriceRepository(session)
        return {
            "product_id": product_id,
            "product_name": product.name,
            "min_price": price_repo.get_min_price(product_id, days=days),
            "max_price": price_repo.get_max_price(product_id, days=days),
            "avg_price": price_repo.get_avg_price(product_id, days=days),
            "count": len(df),
            "prices": df.reset_index().to_dict(orient="records"),
        }


@app.get("/products/{product_id}/analysis", tags=["Analytics"])
async def get_product_analysis(
    product_id: int,
    days: int = Query(90, ge=7, le=365),
):
    """Retorna análise completa de série temporal de um produto."""
    from analytics.report_generator import ReportGenerator

    generator = ReportGenerator()
    report = generator.product_report(product_id, days=days)
    if "error" in report:
        raise HTTPException(status_code=404, detail=report["error"])
    return report


# ─────────────────────────────────────────────────────────────────────────────
# Alertas
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/alerts", tags=["Alertas"])
async def list_alerts(
    status: Optional[str] = Query(None, description="pending | sent | failed"),
    alert_type: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
):
    """Lista alertas gerados pelo sistema."""
    from database.connection import get_session
    from database.models import Alert, AlertStatus
    from sqlalchemy import select

    with get_session() as session:
        q = select(Alert).order_by(Alert.created_at.desc()).limit(limit)
        if status:
            q = q.where(Alert.status == status)
        if alert_type:
            q = q.where(Alert.alert_type == alert_type)
        alerts = list(session.scalars(q))
        return [
            {
                "id": a.id,
                "product_id": a.product_id,
                "alert_type": a.alert_type.value,
                "status": a.status.value,
                "title": a.title,
                "message": a.message,
                "current_price": a.current_price,
                "previous_price": a.previous_price,
                "change_pct": a.change_pct,
                "confidence": a.confidence,
                "created_at": a.created_at.isoformat(),
            }
            for a in alerts
        ]


# ─────────────────────────────────────────────────────────────────────────────
# Oportunidades
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/opportunities", tags=["Analytics"])
async def get_opportunities():
    """Lista os melhores produtos para compra agora (maior oportunidade)."""
    from analytics.report_generator import ReportGenerator

    generator = ReportGenerator()
    data = generator.opportunities_report()
    return {"count": len(data), "opportunities": data}


# ─────────────────────────────────────────────────────────────────────────────
# Scraping Manual
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/scrape/run", tags=["Scraping"])
async def trigger_scraping(store_id: Optional[int] = Query(None)):
    """Dispara scraping manual imediato (não aguarda resposta — async)."""
    import asyncio
    from scraper.pipeline import run_scraping_pipeline

    logger.info(f"Scraping manual disparado via API (store_id={store_id})")
    # Em produção, usar BackgroundTasks do FastAPI
    asyncio.create_task(run_scraping_pipeline(store_id=store_id))
    return {"message": "Scraping iniciado em background.", "store_id": store_id}


@app.post("/alerts/dispatch", tags=["Alertas"])
async def dispatch_alerts():
    """Força o despacho imediato de alertas pendentes."""
    from alerts.dispatcher import AlertDispatcher

    dispatcher = AlertDispatcher()
    sent = await dispatcher.dispatch_pending()
    return {"alerts_sent": sent}


# ─────────────────────────────────────────────────────────────────────────────
# Stores
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/stores", tags=["Lojas"])
async def list_stores():
    """Lista todas as lojas cadastradas."""
    from database.connection import get_session
    from database.repository import StoreRepository

    with get_session() as session:
        repo = StoreRepository(session)
        stores = repo.get_all_active()
        return [
            {
                "id": s.id,
                "name": s.name,
                "base_url": s.base_url,
                "scraper_class": s.scraper_class,
                "is_active": s.is_active,
            }
            for s in stores
        ]
