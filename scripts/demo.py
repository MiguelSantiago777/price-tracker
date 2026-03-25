"""
scripts/demo.py
────────────────
Script de demonstração: popula o banco com dados fictícios
e executa análise completa sem precisar de browser.
Útil para testar o pipeline analítico localmente.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from datetime import datetime, timedelta
import random
import numpy as np
from loguru import logger
from rich.console import Console
from rich.panel import Panel

from config.logging_config import setup_logging
from database.connection import init_db, get_session
from database.repository import StoreRepository, ProductRepository, PriceRepository, AlertRepository
from analytics.anomaly_detector import AnomalyDetector
from analytics.report_generator import ReportGenerator

console = Console()
setup_logging()


def seed_fake_data():
    """Popula banco com produtos e histórico de preços simulados."""
    init_db()

    with get_session() as session:
        store_repo = StoreRepository(session)
        prod_repo = ProductRepository(session)
        price_repo = PriceRepository(session)

        # Cria loja
        store = store_repo.get_by_url("https://www.mercadolivre.com.br")
        if not store:
            store = store_repo.create("Mercado Livre Demo", "https://www.mercadolivre.com.br", "MercadoLivreScraper")

        products_data = [
            {
                "name": "Smartphone Samsung Galaxy A55 5G 256GB",
                "url": "https://www.mercadolivre.com.br/smartphone-samsung-a55/MLB123",
                "base_price": 1899.0,
                "pattern": "stable",
            },
            {
                "name": "Notebook Dell Inspiron 15 i5 16GB 512GB SSD",
                "url": "https://www.mercadolivre.com.br/notebook-dell-i5/MLB456",
                "base_price": 3499.0,
                "pattern": "fake_promo",  # Vai simular falsa promoção
            },
            {
                "name": "Fone Bluetooth JBL Tune 510BT",
                "url": "https://www.mercadolivre.com.br/fone-jbl-tune510/MLB789",
                "base_price": 299.0,
                "pattern": "dropping",
            },
            {
                "name": "Smart TV LG 55\" 4K OLED",
                "url": "https://www.mercadolivre.com.br/tv-lg-55-oled/MLB321",
                "base_price": 5499.0,
                "pattern": "volatile",
            },
        ]

        for pd_data in products_data:
            product = prod_repo.create_or_update(
                store_id=store.id,
                url=pd_data["url"],
                name=pd_data["name"],
                category="Eletrônicos",
            )

            # Gera 90 dias de histórico
            base = pd_data["base_price"]
            now = datetime.utcnow()

            for day in range(90, 0, -1):
                ts = now - timedelta(days=day)
                pattern = pd_data["pattern"]

                if pattern == "stable":
                    price = base + random.gauss(0, base * 0.02)

                elif pattern == "fake_promo":
                    # Sobe 30% nos dias 20-30, depois "desconta"
                    if 20 <= day <= 30:
                        price = base * 1.30 + random.gauss(0, 10)
                    elif day < 20:
                        price = base * 1.05 + random.gauss(0, 10)
                    else:
                        price = base + random.gauss(0, base * 0.02)

                elif pattern == "dropping":
                    # Preço caindo gradualmente
                    drop_factor = 1.0 - (90 - day) / 90 * 0.25
                    price = base * drop_factor + random.gauss(0, 5)

                elif pattern == "volatile":
                    # Alta volatilidade
                    price = base + random.gauss(0, base * 0.08)

                price = max(price, base * 0.5)

                from database.models import PriceRecord
                record = PriceRecord(
                    product_id=product.id,
                    price=round(price, 2),
                    in_stock=random.random() > 0.05,
                    scraped_at=ts,
                )
                session.add(record)

            console.print(f"  [green]✓[/green] {pd_data['name'][:50]} — 90 registros")

    console.print("\n[bold green]✅ Dados de demonstração carregados![/bold green]\n")


def run_analysis():
    """Executa análise completa dos produtos seedados."""
    generator = ReportGenerator()
    detector = AnomalyDetector()

    console.print(Panel("[bold cyan]📊 Análise de Séries Temporais[/bold cyan]", border_style="cyan"))

    with get_session() as session:
        prod_repo = ProductRepository(session)
        price_repo = PriceRepository(session)
        products = prod_repo.get_all_active()

        for product in products:
            console.print(f"\n[bold yellow]🔍 {product.name[:60]}[/bold yellow]")

            df = prod_repo.get_price_history_df(product.id, days=90)
            if df.empty:
                console.print("  Sem dados.")
                continue

            analysis = detector.analyze_price_series(df)
            min_price = price_repo.get_min_price(product.id, days=90)
            max_price = price_repo.get_max_price(product.id, days=90)
            avg_30d = price_repo.get_avg_price(product.id, days=30)

            trend_emoji = {"up": "📈", "down": "📉", "stable": "➡️"}.get(analysis.get("trend", ""), "")
            console.print(f"  {trend_emoji} Tendência: [cyan]{analysis.get('trend')}[/cyan] "
                         f"(slope: R${analysis.get('trend_slope_per_day', 0):.2f}/dia)")
            console.print(f"  💰 Min: R${min_price:.2f} | Máx: R${max_price:.2f} | Média 30d: R${avg_30d:.2f}")
            console.print(f"  📊 Volatilidade: {analysis.get('volatility', 0)*100:.1f}% | "
                         f"Outliers: {analysis.get('outliers_count', 0)}")
            console.print(f"  🔮 Previsão 7d: R${analysis.get('forecast_7d', 0):.2f}")

            # Testa detecção de falsa promoção
            latest_price = price_repo.get_latest_price(product.id)
            if latest_price:
                fake = detector.detect_fake_promotion(
                    current_price=latest_price.price,
                    claimed_original=latest_price.price * 1.35,
                    claimed_discount_pct=0.30,
                    min_price_90d=min_price,
                    avg_price_30d=avg_30d,
                )
                status = "[red]⚠️ FALSA PROMOÇÃO[/red]" if fake["is_fake"] else "[green]✓ Promoção legítima[/green]"
                console.print(f"  Promoção simulada de 30%: {status} "
                             f"(confiança de falsidade: {fake['confidence']*100:.0f}%)")

    # Tabela de oportunidades
    console.print("\n")
    generator.print_opportunities_table()

    # Export
    path = generator.export_opportunities_csv()
    if path:
        console.print(f"\n[dim]Relatório exportado: {path}[/dim]")


if __name__ == "__main__":
    console.print(Panel.fit(
        "[bold cyan]🛒 PriceTracker — Demo[/bold cyan]\n[dim]Gerando dados e executando análise...[/dim]",
        border_style="cyan"
    ))

    console.print("\n[bold]1. Populando banco de dados com dados simulados...[/bold]")
    seed_fake_data()

    console.print("[bold]2. Executando análise analítica...[/bold]\n")
    run_analysis()

    console.print("\n[bold green]✅ Demo concluída![/bold green]")
    console.print("Execute [cyan]python main.py --help[/cyan] para ver todos os comandos disponíveis.")
