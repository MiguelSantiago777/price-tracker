"""
analytics/report_generator.py
──────────────────────────────
Gera relatórios analíticos em CSV, JSON e texto formatado.
Integra dados do banco com o AnomalyDetector.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd
from loguru import logger
from rich.console import Console
from rich.table import Table

from analytics.anomaly_detector import AnomalyDetector
from config.settings import settings
from database.connection import get_session
from database.models import Alert, AlertType, PriceRecord, Product
from database.repository import PriceRepository, ProductRepository

console = Console()
EXPORT_DIR = Path("exports")
EXPORT_DIR.mkdir(exist_ok=True)


class ReportGenerator:
    def __init__(self):
        self.detector = AnomalyDetector()

    # ── Relatório de produto ──────────────────────────────────────────────
    def product_report(self, product_id: int, days: int = 90) -> dict:
        """Relatório completo de um produto com análise de série temporal."""
        with get_session() as session:
            prod_repo = ProductRepository(session)
            price_repo = PriceRepository(session)

            product = prod_repo.get_by_id(product_id)
            if not product:
                return {"error": f"Produto #{product_id} não encontrado"}

            df = prod_repo.get_price_history_df(product_id, days=days)
            latest = price_repo.get_latest_price(product_id)
            min_ever = price_repo.get_min_price(product_id)
            max_ever = price_repo.get_max_price(product_id)
            avg_30d = price_repo.get_avg_price(product_id, days=30)

        if df.empty:
            return {"error": "Sem dados de preço para este produto"}

        analysis = self.detector.full_report(df, product_name=product.name)
        pre_promo = self.detector.detect_pre_promo_inflation(df)

        report = {
            "product_id": product_id,
            "product_name": product.name,
            "url": product.url,
            "current_price": latest.price if latest else None,
            "min_price_ever": min_ever,
            "max_price_ever": max_ever,
            "avg_price_30d": round(avg_30d, 2) if avg_30d else None,
            "period_days": days,
            "records_count": len(df),
            **analysis,
            "pre_promo_inflation": pre_promo,
        }
        return report

    # ── Relatório de oportunidades ────────────────────────────────────────
    def opportunities_report(self, days: int = 30) -> list[dict]:
        """Lista produtos com melhor oportunidade de compra agora."""
        opportunities = []

        with get_session() as session:
            prod_repo = ProductRepository(session)
            price_repo = PriceRepository(session)

            products = prod_repo.get_all_active()

            for product in products:
                latest = prod_repo.get_latest_price(product.id)
                if not latest or not latest.in_stock:
                    continue

                min_90d = price_repo.get_min_price(product.id, days=90)
                avg_30d = price_repo.get_avg_price(product.id, days=30)

                if not min_90d or not avg_30d:
                    continue

                current = latest.price
                discount_vs_avg = (avg_30d - current) / avg_30d if avg_30d > 0 else 0
                distance_from_min = (current - min_90d) / min_90d if min_90d > 0 else 0

                # Score de oportunidade: 0 a 100
                score = 0
                if discount_vs_avg > 0:
                    score += min(discount_vs_avg * 200, 50)
                if distance_from_min < 0.05:
                    score += 30  # Preço próximo ao mínimo histórico
                if latest.in_stock:
                    score += 20

                if score >= 30:
                    opportunities.append({
                        "product_id": product.id,
                        "product_name": product.name[:60],
                        "current_price": current,
                        "avg_price_30d": round(avg_30d, 2),
                        "min_price_90d": round(min_90d, 2),
                        "discount_vs_avg_pct": round(discount_vs_avg * 100, 1),
                        "distance_from_min_pct": round(distance_from_min * 100, 1),
                        "opportunity_score": round(score, 1),
                        "url": product.url,
                    })

        return sorted(opportunities, key=lambda x: x["opportunity_score"], reverse=True)

    # ── Export CSV ────────────────────────────────────────────────────────
    def export_price_history_csv(self, product_id: int, days: int = 90) -> Path:
        """Exporta histórico de preços para CSV."""
        with get_session() as session:
            prod_repo = ProductRepository(session)
            df = prod_repo.get_price_history_df(product_id, days=days)
            product = prod_repo.get_by_id(product_id)

        if df.empty:
            logger.warning(f"Sem dados para exportar: produto #{product_id}")
            return None

        filename = EXPORT_DIR / f"price_history_{product_id}_{datetime.now():%Y%m%d_%H%M%S}.csv"
        df.to_csv(filename)
        logger.info(f"Exportado: {filename}")
        return filename

    def export_opportunities_csv(self) -> Path:
        """Exporta relatório de oportunidades para CSV."""
        data = self.opportunities_report()
        if not data:
            logger.warning("Nenhuma oportunidade encontrada.")
            return None
        df = pd.DataFrame(data)
        filename = EXPORT_DIR / f"opportunities_{datetime.now():%Y%m%d_%H%M%S}.csv"
        df.to_csv(filename, index=False)
        logger.info(f"Exportado: {filename} ({len(data)} oportunidades)")
        return filename

    # ── Display no terminal (Rich) ────────────────────────────────────────
    def print_opportunities_table(self) -> None:
        """Exibe tabela de oportunidades no terminal com Rich."""
        data = self.opportunities_report()
        if not data:
            console.print("[yellow]Nenhuma oportunidade encontrada.[/yellow]")
            return

        table = Table(title="🛒 Oportunidades de Compra", show_lines=True)
        table.add_column("Produto", style="cyan", max_width=40)
        table.add_column("Preço Atual", style="green", justify="right")
        table.add_column("Média 30d", justify="right")
        table.add_column("Mín. 90d", justify="right")
        table.add_column("Desc. vs Média", justify="right")
        table.add_column("Score", justify="center")

        for item in data[:20]:
            table.add_row(
                item["product_name"],
                f"R${item['current_price']:.2f}",
                f"R${item['avg_price_30d']:.2f}",
                f"R${item['min_price_90d']:.2f}",
                f"[green]{item['discount_vs_avg_pct']:.1f}%[/green]" if item["discount_vs_avg_pct"] > 0 else f"[red]{item['discount_vs_avg_pct']:.1f}%[/red]",
                f"[bold]{item['opportunity_score']:.0f}[/bold]",
            )

        console.print(table)
