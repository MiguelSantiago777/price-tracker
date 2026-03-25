"""
analytics/anomaly_detector.py
──────────────────────────────
Motor analítico para detecção de anomalias de preço:
  - Falsas promoções (preço inflado antes do desconto)
  - Outliers estatísticos (Z-Score, IQR)
  - Tendências de preço (regressão linear)
  - Sazonalidade e padrões suspeitos
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd
from loguru import logger
from scipy import stats


@dataclass
class FakePromoResult:
    is_fake: bool
    confidence: float  # 0.0 a 1.0
    reason: str
    signals: list[str]


class AnomalyDetector:
    """
    Detecta anomalias e falsas promoções em séries temporais de preços.
    """

    # ── Detecção de Falsa Promoção ────────────────────────────────────────
    def detect_fake_promotion(
        self,
        current_price: float,
        claimed_original: float,
        claimed_discount_pct: Optional[float],
        min_price_90d: Optional[float],
        avg_price_30d: Optional[float],
    ) -> dict:
        """
        Analisa se uma promoção é verdadeira ou falsa com base em:
        1. O "preço original" nunca foi praticado (ou foi por < 7 dias)
        2. O desconto real é menor que o anunciado
        3. O preço atual não é o mínimo real dos últimos 90 dias
        4. Houve inflação artificial antes do desconto
        """
        signals: list[str] = []
        confidence_score = 0.0

        if min_price_90d is None or avg_price_30d is None:
            return {"is_fake": False, "confidence": 0.0, "reason": "Histórico insuficiente", "signals": []}

        # ── Sinal 1: Preço "original" acima da média real ─────────────────
        if claimed_original > avg_price_30d * 1.15:
            inflation = (claimed_original - avg_price_30d) / avg_price_30d
            signals.append(
                f"Preço 'original' R${claimed_original:.2f} é {inflation*100:.1f}% "
                f"acima da média real de 30 dias (R${avg_price_30d:.2f})"
            )
            confidence_score += min(inflation * 0.8, 0.35)

        # ── Sinal 2: Preço atual não é o mínimo real ──────────────────────
        if current_price > min_price_90d * 1.05:
            gap = (current_price - min_price_90d) / min_price_90d
            signals.append(
                f"Preço atual R${current_price:.2f} está {gap*100:.1f}% acima "
                f"do mínimo real de 90 dias (R${min_price_90d:.2f})"
            )
            confidence_score += min(gap * 0.5, 0.25)

        # ── Sinal 3: Desconto anunciado vs desconto real ───────────────────
        if claimed_discount_pct is not None:
            real_discount = (claimed_original - current_price) / claimed_original
            real_vs_avg_discount = (avg_price_30d - current_price) / avg_price_30d
            if real_vs_avg_discount < claimed_discount_pct * 0.5:
                signals.append(
                    f"Desconto anunciado de {claimed_discount_pct*100:.0f}% vs desconto real "
                    f"vs média de {real_vs_avg_discount*100:.1f}%"
                )
                confidence_score += 0.20

        # ── Sinal 4: Preço "original" é absurdamente alto ─────────────────
        if claimed_original > avg_price_30d * 1.5:
            signals.append(
                f"Preço 'original' (R${claimed_original:.2f}) é {((claimed_original/avg_price_30d)-1)*100:.0f}% "
                f"acima da média histórica — provável manipulação"
            )
            confidence_score += 0.25

        confidence_score = min(confidence_score, 1.0)
        is_fake = confidence_score >= 0.40 and len(signals) >= 2

        if is_fake:
            reason = (
                f"Possível falsa promoção detectada (confiança: {confidence_score*100:.0f}%). "
                + " | ".join(signals[:2])
            )
        else:
            reason = f"Promoção parece legítima (confiança de falsidade: {confidence_score*100:.0f}%)"

        return {
            "is_fake": is_fake,
            "confidence": round(confidence_score, 3),
            "reason": reason,
            "signals": signals,
        }

    # ── Análise de Série Temporal ─────────────────────────────────────────
    def analyze_price_series(self, df: pd.DataFrame) -> dict:
        """
        Análise completa de uma série temporal de preços.

        Parâmetros:
            df: DataFrame com index datetime e coluna 'price'

        Retorna dict com:
            - trend: 'up' | 'down' | 'stable'
            - trend_slope: variação por dia (R$)
            - volatility: desvio padrão relativo
            - outliers: lista de timestamps com preços anômalos
            - support_level: preço de suporte (mínimo recorrente)
            - resistance_level: preço de resistência (máximo recorrente)
            - stats: min, max, mean, median, std
        """
        if df.empty or len(df) < 3:
            return {"error": "Dados insuficientes para análise"}

        prices = df["price"].dropna()
        if len(prices) < 3:
            return {"error": "Menos de 3 registros válidos"}

        # ── Estatísticas básicas ──────────────────────────────────────────
        basic_stats = {
            "min": float(prices.min()),
            "max": float(prices.max()),
            "mean": float(prices.mean()),
            "median": float(prices.median()),
            "std": float(prices.std()),
            "count": int(len(prices)),
        }

        # ── Tendência via regressão linear ────────────────────────────────
        x = np.arange(len(prices))
        slope, intercept, r_value, p_value, std_err = stats.linregress(x, prices.values)

        if p_value < 0.05:  # Tendência estatisticamente significativa
            if slope > 0.1:
                trend = "up"
            elif slope < -0.1:
                trend = "down"
            else:
                trend = "stable"
        else:
            trend = "stable"

        # ── Volatilidade ──────────────────────────────────────────────────
        volatility = float(prices.std() / prices.mean()) if prices.mean() > 0 else 0.0

        # ── Detecção de outliers com Z-Score ─────────────────────────────
        z_scores = np.abs(stats.zscore(prices.values))
        outlier_mask = z_scores > 2.5
        outlier_timestamps = df.index[outlier_mask].tolist() if outlier_mask.any() else []

        # ── Detecção de outliers com IQR (complementar) ───────────────────
        q1, q3 = prices.quantile(0.25), prices.quantile(0.75)
        iqr = q3 - q1
        lower_fence = q1 - 1.5 * iqr
        upper_fence = q3 + 1.5 * iqr
        iqr_outliers = prices[(prices < lower_fence) | (prices > upper_fence)]

        # ── Suporte e Resistência ─────────────────────────────────────────
        support = float(prices.quantile(0.10))
        resistance = float(prices.quantile(0.90))

        # ── Previsão simples (próximos 7 dias) ────────────────────────────
        next_7 = float(slope * (len(prices) + 7) + intercept)
        forecast_7d = max(0, next_7)

        return {
            "trend": trend,
            "trend_slope_per_day": round(float(slope), 4),
            "trend_r_squared": round(float(r_value ** 2), 3),
            "volatility": round(volatility, 4),
            "outliers_count": int(outlier_mask.sum()),
            "outliers_zscore": [str(ts) for ts in outlier_timestamps[:5]],
            "iqr_outliers_count": int(len(iqr_outliers)),
            "support_level": round(support, 2),
            "resistance_level": round(resistance, 2),
            "forecast_7d": round(forecast_7d, 2),
            "stats": basic_stats,
        }

    # ── Padrão de Inflação Pré-Promoção ──────────────────────────────────
    def detect_pre_promo_inflation(self, df: pd.DataFrame, window_days: int = 7) -> dict:
        """
        Detecta se houve inflação artificial de preço nos N dias
        antes de uma queda (padrão clássico de falsa promoção).
        """
        if df.empty or len(df) < window_days * 2:
            return {"detected": False, "reason": "Histórico insuficiente"}

        prices = df["price"].resample("D").mean().dropna()
        if len(prices) < window_days * 2:
            return {"detected": False, "reason": "Histórico diário insuficiente"}

        # Identifica quedas significativas (> 10%)
        pct_change = prices.pct_change()
        drops = pct_change[pct_change < -0.10]

        suspicious_events = []
        for drop_date in drops.index:
            # Olha os N dias antes da queda
            window_start = drop_date - pd.Timedelta(days=window_days)
            pre_drop = prices[window_start:drop_date]
            if len(pre_drop) < 3:
                continue
            pre_slope, *_ = stats.linregress(np.arange(len(pre_drop)), pre_drop.values)
            # Se o preço estava subindo antes da queda → suspeito
            if pre_slope > 0.5:  # subindo mais de R$0,50/dia
                suspicious_events.append({
                    "drop_date": str(drop_date.date()),
                    "pre_drop_slope": round(float(pre_slope), 2),
                    "drop_pct": round(float(pct_change[drop_date]) * 100, 1),
                })

        detected = len(suspicious_events) > 0
        return {
            "detected": detected,
            "suspicious_events": suspicious_events,
            "reason": (
                f"Inflação pré-promoção detectada em {len(suspicious_events)} evento(s)"
                if detected
                else "Sem padrão de inflação detectado"
            ),
        }

    # ── Relatório Completo ────────────────────────────────────────────────
    def full_report(self, df: pd.DataFrame, product_name: str = "") -> dict:
        """Gera relatório analítico completo de um produto."""
        analysis = self.analyze_price_series(df)
        pre_promo = self.detect_pre_promo_inflation(df)

        return {
            "product": product_name,
            "analysis_date": pd.Timestamp.now().isoformat(),
            "price_analysis": analysis,
            "pre_promo_inflation": pre_promo,
        }
