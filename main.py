"""
main.py
────────
Ponto de entrada principal do PriceTracker.
CLI com Typer para rodar os diferentes modos de operação.
"""

import asyncio
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel

from config.logging_config import setup_logging
from config.settings import settings

app = typer.Typer(
    name="price-tracker",
    help="🛒 PriceTracker — Sistema de monitoramento de preços em e-commerce",
    add_completion=False,
)
console = Console()


def _banner():
    console.print(
        Panel.fit(
            "[bold cyan]🛒 PriceTracker v1.0[/bold cyan]\n"
            "[dim]Monitoramento · Análise · Alertas[/dim]",
            border_style="cyan",
        )
    )


@app.command("init")
def init_database():
    """Inicializa o banco de dados (cria tabelas e dados iniciais)."""
    setup_logging()
    _banner()

    from database.connection import init_db, get_session
    from database.models import Store

    init_db()

    # Seed: cadastra lojas padrão
    with get_session() as session:
        from database.repository import StoreRepository
        repo = StoreRepository(session)

        stores_seed = [
            ("Mercado Livre", "https://www.mercadolivre.com.br", "MercadoLivreScraper"),
            ("Amazon Brasil", "https://www.amazon.com.br", "AmazonScraper"),
        ]
        for name, url, cls in stores_seed:
            existing = repo.get_by_url(url)
            if not existing:
                repo.create(name=name, base_url=url, scraper_class=cls)
                console.print(f"  [green]✓[/green] Loja cadastrada: {name}")
            else:
                console.print(f"  [dim]→ Já existe: {name}[/dim]")

    console.print("\n[bold green]✅ Banco de dados inicializado![/bold green]")
    console.print("Execute [cyan]python main.py add-product --help[/cyan] para adicionar produtos.")


@app.command("add-product")
def add_product(
    url: str = typer.Option(..., "--url", "-u", help="URL do produto"),
    name: str = typer.Option(..., "--name", "-n", help="Nome do produto"),
    store_id: int = typer.Option(1, "--store", "-s", help="ID da loja (1=ML, 2=Amazon)"),
    category: Optional[str] = typer.Option(None, "--category", "-c"),
):
    """Cadastra um produto para monitoramento."""
    setup_logging()

    from database.connection import get_session
    from database.repository import ProductRepository

    with get_session() as session:
        repo = ProductRepository(session)
        product = repo.create_or_update(
            store_id=store_id,
            url=url,
            name=name,
            category=category,
        )
        console.print(f"[green]✓ Produto cadastrado: #{product.id} — {name}[/green]")


@app.command("scrape")
def run_scrape(
    store_id: Optional[int] = typer.Option(None, "--store", help="ID da loja (None = todas)"),
):
    """Executa coleta imediata de preços."""
    setup_logging()
    _banner()
    console.print(f"[bold]Iniciando scraping...[/bold]")

    from scraper.pipeline import run_scraping_pipeline

    summary = asyncio.run(run_scraping_pipeline(store_id=store_id))
    console.print(f"\n[bold green]✅ Scraping concluído![/bold green]")
    console.print(f"  Job #{summary['job_id']} | Status: {summary['status']}")
    console.print(f"  Sucesso: {summary['products_success']} | Falha: {summary['products_failed']}")
    console.print(f"  Duração: {summary['duration_seconds']}s")


@app.command("schedule")
def run_schedule():
    """Inicia o scheduler de coleta periódica."""
    setup_logging()
    _banner()
    console.print(f"[bold]Iniciando scheduler (intervalo: {settings.schedule_interval_hours}h)...[/bold]")

    from scheduler.job_scheduler import PriceTrackerScheduler

    scheduler = PriceTrackerScheduler()
    asyncio.run(scheduler.start())


@app.command("api")
def run_api(
    host: str = typer.Option(settings.api_host, "--host"),
    port: int = typer.Option(settings.api_port, "--port"),
    reload: bool = typer.Option(False, "--reload", help="Hot reload (dev)"),
):
    """Inicia a API REST FastAPI."""
    setup_logging()
    _banner()
    console.print(f"[bold]Iniciando API em http://{host}:{port}...[/bold]")

    import uvicorn
    uvicorn.run(
        "api.main:app",
        host=host,
        port=port,
        reload=reload,
        log_level=settings.log_level.lower(),
    )


@app.command("report")
def run_report(
    product_id: Optional[int] = typer.Option(None, "--product", "-p", help="ID do produto"),
    days: int = typer.Option(90, "--days", "-d", help="Janela de análise em dias"),
    opportunities: bool = typer.Option(False, "--opportunities", "-o", help="Mostrar oportunidades"),
    export: bool = typer.Option(False, "--export", "-e", help="Exportar para CSV"),
):
    """Gera relatório analítico de preços."""
    setup_logging()
    _banner()

    from analytics.report_generator import ReportGenerator
    import json

    generator = ReportGenerator()

    if opportunities:
        generator.print_opportunities_table()
        if export:
            path = generator.export_opportunities_csv()
            if path:
                console.print(f"[green]Exportado: {path}[/green]")

    elif product_id:
        report = generator.product_report(product_id, days=days)
        if "error" in report:
            console.print(f"[red]Erro: {report['error']}[/red]")
        else:
            console.print_json(json.dumps(report, indent=2, default=str))
            if export:
                path = generator.export_price_history_csv(product_id, days=days)
                if path:
                    console.print(f"[green]Exportado: {path}[/green]")
    else:
        console.print("[yellow]Especifique --product ID ou use --opportunities[/yellow]")
        raise typer.Exit(1)


@app.command("alerts")
def dispatch_alerts():
    """Despacha alertas pendentes manualmente."""
    setup_logging()

    from alerts.dispatcher import AlertDispatcher

    dispatcher = AlertDispatcher()
    sent = asyncio.run(dispatcher.dispatch_pending())
    console.print(f"[green]✓ {sent} alerta(s) despachado(s)[/green]")


@app.command("all")
def run_all():
    """Inicia o sistema completo: scheduler + API (em processos separados)."""
    import subprocess
    import sys
    import os

    setup_logging()
    _banner()
    console.print("[bold]Modo completo: API + Scheduler[/bold]")
    console.print("[dim]Use Ctrl+C para encerrar[/dim]\n")

    # Inicializa banco
    from database.connection import init_db
    init_db()

    # Em produção, use supervisord ou Docker Compose para separar os processos
    # Aqui rodamos apenas o scheduler (que inclui a coleta)
    from scheduler.job_scheduler import PriceTrackerScheduler
    scheduler = PriceTrackerScheduler()
    asyncio.run(scheduler.start())


if __name__ == "__main__":
    app()
