"""
alerts/dispatcher.py
─────────────────────
Despachante de alertas: envia notificações pendentes via
Telegram, e-mail SMTP e webhook HTTP.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Optional

import httpx
from loguru import logger

from config.settings import settings
from database.connection import get_session
from database.models import Alert, AlertType
from database.repository import AlertRepository, ProductRepository


class AlertDispatcher:
    """Orquestra o envio de alertas pendentes via múltiplos canais."""

    async def dispatch_pending(self) -> int:
        """Busca e despacha todos os alertas pendentes. Retorna contagem enviada."""
        sent = 0

        with get_session() as session:
            alert_repo = AlertRepository(session)
            prod_repo = ProductRepository(session)
            alerts = alert_repo.get_pending()

            if not alerts:
                logger.debug("Nenhum alerta pendente.")
                return 0

            logger.info(f"Despachando {len(alerts)} alerta(s) pendente(s)...")

            for alert in alerts:
                product = prod_repo.get_by_id(alert.product_id)
                product_name = product.name if product else f"Produto #{alert.product_id}"
                product_url = product.url if product else ""

                success = await self._send_all_channels(alert, product_name, product_url)
                if success:
                    alert_repo.mark_sent(alert.id)
                    sent += 1
                else:
                    alert_repo.mark_failed(alert.id)

        logger.info(f"Alertas enviados: {sent}")
        return sent

    async def _send_all_channels(self, alert: Alert, product_name: str, url: str) -> bool:
        """Envia alerta por todos os canais habilitados. Retorna True se ao menos um ok."""
        message = self._format_message(alert, product_name, url)
        results = []

        if settings.telegram_enabled:
            ok = await self._send_telegram(alert.title, message)
            results.append(ok)

        if settings.email_enabled:
            ok = await self._send_email(alert.title, message)
            results.append(ok)

        if settings.webhook_enabled:
            ok = await self._send_webhook(alert, product_name, url)
            results.append(ok)

        if not results:
            logger.warning("Nenhum canal de alerta habilitado. Configure no .env")
            return True  # Marca como enviado para não acumular

        return any(results)

    def _format_message(self, alert: Alert, product_name: str, url: str) -> str:
        """Formata a mensagem de alerta com todos os detalhes."""
        emoji_map = {
            AlertType.PRICE_DROP: "📉",
            AlertType.PRICE_SPIKE: "📈",
            AlertType.LOWEST_EVER: "🏆",
            AlertType.FAKE_PROMOTION: "⚠️",
            AlertType.BACK_IN_STOCK: "✅",
            AlertType.OUT_OF_STOCK: "❌",
            AlertType.ANOMALY: "🔍",
        }
        emoji = emoji_map.get(alert.alert_type, "🔔")

        lines = [
            f"{emoji} *{alert.title}*",
            f"",
            f"📦 **Produto:** {product_name}",
            alert.message,
        ]

        if alert.previous_price and alert.current_price:
            lines.append(f"💰 **Preço anterior:** R${alert.previous_price:.2f}")
            lines.append(f"💰 **Preço atual:** R${alert.current_price:.2f}")

        if alert.change_pct is not None:
            pct = alert.change_pct * 100
            sign = "+" if pct > 0 else ""
            lines.append(f"📊 **Variação:** {sign}{pct:.1f}%")

        if alert.confidence is not None:
            lines.append(f"🎯 **Confiança:** {alert.confidence*100:.0f}%")

        if url:
            lines.append(f"🔗 {url}")

        lines.append(f"\n🕐 {datetime.now():%d/%m/%Y %H:%M}")

        return "\n".join(lines)

    # ── Canal: Telegram ───────────────────────────────────────────────────
    async def _send_telegram(self, title: str, message: str) -> bool:
        if not settings.telegram_bot_token or not settings.telegram_chat_id:
            logger.warning("Telegram: token ou chat_id não configurado.")
            return False

        url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
        payload = {
            "chat_id": settings.telegram_chat_id,
            "text": message,
            "parse_mode": "Markdown",
            "disable_web_page_preview": False,
        }

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code == 200:
                    logger.debug(f"Telegram: alerta enviado.")
                    return True
                else:
                    logger.error(f"Telegram error {resp.status_code}: {resp.text}")
                    return False
        except Exception as e:
            logger.error(f"Telegram exception: {e}")
            return False

    # ── Canal: E-mail ─────────────────────────────────────────────────────
    async def _send_email(self, subject: str, message: str) -> bool:
        if not all([settings.email_username, settings.email_password, settings.email_to]):
            logger.warning("E-mail: configuração incompleta.")
            return False

        try:
            import aiosmtplib
            from email.mime.multipart import MIMEMultipart
            from email.mime.text import MIMEText

            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = settings.email_from or settings.email_username
            msg["To"] = settings.email_to

            # Texto puro
            msg.attach(MIMEText(message, "plain", "utf-8"))

            # HTML simples
            html_body = message.replace("\n", "<br>").replace("**", "<b>").replace("*", "")
            html = f"<html><body><p>{html_body}</p></body></html>"
            msg.attach(MIMEText(html, "html", "utf-8"))

            await aiosmtplib.send(
                msg,
                hostname=settings.email_smtp_host,
                port=settings.email_smtp_port,
                username=settings.email_username,
                password=settings.email_password,
                start_tls=True,
            )
            logger.debug(f"E-mail enviado para {settings.email_to}")
            return True

        except Exception as e:
            logger.error(f"E-mail exception: {e}")
            return False

    # ── Canal: Webhook ────────────────────────────────────────────────────
    async def _send_webhook(self, alert: Alert, product_name: str, url: str) -> bool:
        if not settings.webhook_url:
            return False

        payload = {
            "event": alert.alert_type.value,
            "title": alert.title,
            "message": alert.message,
            "product_name": product_name,
            "product_url": url,
            "previous_price": alert.previous_price,
            "current_price": alert.current_price,
            "change_pct": alert.change_pct,
            "confidence": alert.confidence,
            "timestamp": datetime.utcnow().isoformat(),
        }

        headers = {"Content-Type": "application/json"}
        if settings.webhook_secret:
            headers["X-Webhook-Secret"] = settings.webhook_secret

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(settings.webhook_url, json=payload, headers=headers)
                if resp.status_code < 300:
                    logger.debug(f"Webhook enviado: {resp.status_code}")
                    return True
                else:
                    logger.error(f"Webhook error {resp.status_code}: {resp.text[:200]}")
                    return False
        except Exception as e:
            logger.error(f"Webhook exception: {e}")
            return False
