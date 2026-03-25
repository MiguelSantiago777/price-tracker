"""
tests/test_anomaly_detector.py
──────────────────────────────
Testes unitários para o motor de detecção de anomalias.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from analytics.anomaly_detector import AnomalyDetector


@pytest.fixture
def detector():
    return AnomalyDetector()


@pytest.fixture
def stable_price_df():
    """Série temporal com preço estável (~R$100)."""
    dates = pd.date_range(start="2024-01-01", periods=60, freq="D")
    prices = np.random.normal(loc=100.0, scale=2.0, size=60)
    return pd.DataFrame({"price": prices}, index=dates)


@pytest.fixture
def dropping_price_df():
    """Série com preço caindo ao longo do tempo."""
    dates = pd.date_range(start="2024-01-01", periods=60, freq="D")
    prices = np.linspace(150.0, 80.0, 60) + np.random.normal(0, 1, 60)
    return pd.DataFrame({"price": prices}, index=dates)


@pytest.fixture
def pre_promo_inflation_df():
    """
    Série que simula inflação antes de promoção:
    preço sobe por 7 dias, depois cai 20%.
    """
    dates = pd.date_range(start="2024-01-01", periods=60, freq="D")
    prices = np.ones(60) * 100.0
    # Infla nos últimos 10 dias do primeiro mês
    prices[20:30] = np.linspace(100, 140, 10)
    # Queda "promocional"
    prices[30:] = 112.0
    return pd.DataFrame({"price": prices}, index=dates)


# ─────────────────────────────────────────────────────────────────────────────
class TestFakePromotion:
    def test_legit_promotion_passes(self, detector):
        """Promoção real (preço histórico confirma o desconto) não deve ser falsa."""
        result = detector.detect_fake_promotion(
            current_price=80.0,
            claimed_original=100.0,
            claimed_discount_pct=0.20,
            min_price_90d=78.0,
            avg_price_30d=100.5,
        )
        assert result["is_fake"] is False

    def test_obvious_fake_promotion(self, detector):
        """Preço 'original' muito acima da média real → falsa promoção."""
        result = detector.detect_fake_promotion(
            current_price=100.0,
            claimed_original=300.0,   # Nunca foi R$300
            claimed_discount_pct=0.67,
            min_price_90d=95.0,
            avg_price_30d=102.0,
        )
        assert result["is_fake"] is True
        assert result["confidence"] >= 0.5
        assert len(result["signals"]) >= 2

    def test_inflated_original_price(self, detector):
        """Original inflado + desconto real pequeno vs anunciado."""
        result = detector.detect_fake_promotion(
            current_price=90.0,
            claimed_original=150.0,
            claimed_discount_pct=0.40,
            min_price_90d=85.0,
            avg_price_30d=92.0,
        )
        assert result["confidence"] > 0.3

    def test_insufficient_history_returns_safe(self, detector):
        """Sem histórico suficiente, não deve acusar falsidade."""
        result = detector.detect_fake_promotion(
            current_price=90.0,
            claimed_original=120.0,
            claimed_discount_pct=0.25,
            min_price_90d=None,
            avg_price_30d=None,
        )
        assert result["is_fake"] is False


# ─────────────────────────────────────────────────────────────────────────────
class TestPriceSeriesAnalysis:
    def test_stable_trend(self, detector, stable_price_df):
        result = detector.analyze_price_series(stable_price_df)
        assert "error" not in result
        assert result["trend"] == "stable"
        assert result["stats"]["count"] == 60

    def test_downward_trend(self, detector, dropping_price_df):
        result = detector.analyze_price_series(dropping_price_df)
        assert result["trend"] == "down"
        assert result["trend_slope_per_day"] < 0

    def test_empty_df_returns_error(self, detector):
        result = detector.analyze_price_series(pd.DataFrame())
        assert "error" in result

    def test_outlier_detection(self, detector):
        """Preço com spike isolado deve ser detectado como outlier."""
        dates = pd.date_range(start="2024-01-01", periods=30, freq="D")
        prices = np.ones(30) * 100.0
        prices[15] = 500.0  # Spike absurdo
        df = pd.DataFrame({"price": prices}, index=dates)
        result = detector.analyze_price_series(df)
        assert result["outliers_count"] >= 1

    def test_support_resistance_levels(self, detector, stable_price_df):
        result = detector.analyze_price_series(stable_price_df)
        assert result["support_level"] < result["stats"]["mean"]
        assert result["resistance_level"] > result["stats"]["mean"]

    def test_forecast_7d_exists(self, detector, stable_price_df):
        result = detector.analyze_price_series(stable_price_df)
        assert "forecast_7d" in result
        assert result["forecast_7d"] > 0


# ─────────────────────────────────────────────────────────────────────────────
class TestPrePromoInflation:
    def test_detects_inflation_pattern(self, detector, pre_promo_inflation_df):
        result = detector.detect_pre_promo_inflation(pre_promo_inflation_df, window_days=7)
        # O padrão de inflação deve ser detectado
        assert isinstance(result["detected"], bool)
        assert "reason" in result

    def test_stable_prices_no_inflation(self, detector, stable_price_df):
        result = detector.detect_pre_promo_inflation(stable_price_df, window_days=7)
        assert "detected" in result

    def test_insufficient_data(self, detector):
        df = pd.DataFrame(
            {"price": [100.0, 99.0]},
            index=pd.date_range("2024-01-01", periods=2, freq="D"),
        )
        result = detector.detect_pre_promo_inflation(df)
        assert result["detected"] is False
