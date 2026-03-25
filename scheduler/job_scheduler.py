"""
scheduler/job_scheduler.py
──────────────────────────
Agendamento de jobs periódicos com APScheduler.
Suporta intervalo fixo (cada N horas) e cron expression.
Persiste estado dos jobs e envia alertas após cada coleta.
"""

from __future__ import annotations

import asyncio
from datetime import datetime

from apscheduler.executors.asyncio import AsyncIOExecutor
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from loguru import logger
from pytz import timezone

from config.settings import settings


def create_scheduler() -> AsyncIOScheduler:
    """Cria e configura o scheduler APScheduler."""
    tz = timezone(settings.schedule_timezone)

    jobstores = {
        "default": SQLAlchemyJobStore(url=settings.database_url.replace("sqlite:///", "sqlite:///"))
    }
    executors = {
        "default": AsyncIOExecutor(),
    }
    job_defaults = {
        "coalesce": True,       # Não acumula execuções perdidas
        "max_instances": 1,     # Apenas 1 instância simultânea por job
        "misfire_grace_time": 300,  # 5 min de tolerância
    }

    scheduler = AsyncIOScheduler(
        jobstores=jobstores,
        executors=executors,
        job_defaults=job_defaults,
        timezone=tz,
    )
    return scheduler


async def scraping_job() -> None:
    """Job executado pelo scheduler: roda o pipeline completo."""
    from scraper.pipeline import run_scraping_pipeline
    from alerts.dispatcher import AlertDispatcher

    logger.info(f"[Scheduler] Iniciando coleta periódica — {datetime.now():%Y-%m-%d %H:%M:%S}")
    try:
        summary = await run_scraping_pipeline()
        logger.info(f"[Scheduler] Coleta concluída: {summary}")

        # Despacha alertas pendentes
        dispatcher = AlertDispatcher()
        await dispatcher.dispatch_pending()
    except Exception as e:
        logger.error(f"[Scheduler] Erro no job de scraping: {e}", exc_info=True)


async def alert_dispatch_job() -> None:
    """Job dedicado ao despacho de alertas (roda mais frequentemente)."""
    from alerts.dispatcher import AlertDispatcher
    dispatcher = AlertDispatcher()
    await dispatcher.dispatch_pending()


class PriceTrackerScheduler:
    """Gerencia o ciclo de vida completo do scheduler."""

    def __init__(self):
        self.scheduler = create_scheduler()

    def setup_jobs(self) -> None:
        """Registra todos os jobs no scheduler."""
        # ── Job de scraping periódico ─────────────────────────────────────
        self.scheduler.add_job(
            scraping_job,
            trigger=IntervalTrigger(hours=settings.schedule_interval_hours),
            id="scraping_pipeline",
            name="Pipeline de Scraping",
            replace_existing=True,
        )
        logger.info(
            f"Job 'scraping_pipeline' agendado a cada {settings.schedule_interval_hours}h"
        )

        # ── Job de despacho de alertas (a cada 15 min) ────────────────────
        self.scheduler.add_job(
            alert_dispatch_job,
            trigger=IntervalTrigger(minutes=15),
            id="alert_dispatcher",
            name="Despacho de Alertas",
            replace_existing=True,
        )
        logger.info("Job 'alert_dispatcher' agendado a cada 15 minutos")

    async def start(self) -> None:
        """Inicia o scheduler e mantém em execução."""
        if not settings.schedule_enabled:
            logger.warning("Scheduler desabilitado via configuração. Saindo.")
            return

        self.setup_jobs()
        self.scheduler.start()
        logger.info("✅ Scheduler iniciado. Aguardando jobs...")

        # Executa imediatamente na primeira vez
        await scraping_job()

        try:
            while True:
                await asyncio.sleep(60)
        except (KeyboardInterrupt, SystemExit):
            logger.info("Scheduler interrompido.")
        finally:
            self.scheduler.shutdown(wait=False)

    def list_jobs(self) -> None:
        """Lista todos os jobs e próximas execuções."""
        from rich.console import Console
        from rich.table import Table

        console = Console()
        table = Table(title="📅 Jobs Agendados")
        table.add_column("ID", style="cyan")
        table.add_column("Nome")
        table.add_column("Próxima Execução", style="green")

        if not self.scheduler.running:
            self.scheduler.start(paused=True)

        for job in self.scheduler.get_jobs():
            next_run = str(job.next_run_time) if job.next_run_time else "N/A"
            table.add_row(job.id, job.name, next_run)

        console.print(table)
