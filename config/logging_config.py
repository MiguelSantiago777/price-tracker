"""
config/logging_config.py
────────────────────────
Configuração centralizada de logs com Loguru.
Suporta saída em console (colorida) e arquivo rotativo.
"""

import sys
from pathlib import Path

from loguru import logger

from config.settings import settings


def setup_logging() -> None:
    """Inicializa o sistema de logging."""
    logger.remove()  # Remove o handler padrão

    log_format = (
        "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> — "
        "<level>{message}</level>"
    )

    # Console
    logger.add(
        sys.stderr,
        format=log_format,
        level=settings.log_level,
        colorize=True,
        enqueue=True,
    )

    # Arquivo rotativo
    log_path = Path(settings.log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    logger.add(
        log_path,
        format=log_format,
        level=settings.log_level,
        rotation="10 MB",
        retention="30 days",
        compression="zip",
        enqueue=True,
        encoding="utf-8",
    )

    logger.info(f"Logging inicializado | env={settings.environment} | level={settings.log_level}")
