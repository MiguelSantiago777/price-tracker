"""
tests/test_repository.py
─────────────────────────
Testes de integração para a camada de repositório.
Usa SQLite em memória — sem necessidade de banco externo.
"""

import pytest
from datetime import datetime, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, AlertType, AlertStatus
from database.repository import (
    StoreRepository,
    ProductRepository,
    PriceRepository,
    AlertRepository,
)


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="function")
def engine():
    """Engine SQLite em memória para cada teste."""
    eng = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture(scope="function")
def session(engine):
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    sess = Session()
    yield sess
    sess.rollback()
    sess.close()


@pytest.fixture
def store(session):
    repo = StoreRepository(session)
    s = repo.create("Mercado Livre", "https://www.mercadolivre.com.br", "MercadoLivreScraper")
    session.commit()
    return s


@pytest.fixture
def product(session, store):
    repo = ProductRepository(session)
    p = repo.create_or_update(
        store_id=store.id,
        url="https://www.mercadolivre.com.br/produto/MLB123",
        name="Smartphone Samsung Galaxy A55",
        category="Smartphones",
        brand="Samsung",
    )
    session.commit()
    return p


# ─────────────────────────────────────────────────────────────────────────────
class TestStoreRepository:
    def test_create_store(self, session):
        repo = StoreRepository(session)
        store = repo.create("Amazon", "https://www.amazon.com.br", "AmazonScraper")
        session.commit()
        assert store.id is not None
        assert store.name == "Amazon"
        assert store.is_active is True

    def test_get_all_active(self, session, store):
        repo = StoreRepository(session)
        stores = repo.get_all_active()
        assert len(stores) >= 1
        assert any(s.id == store.id for s in stores)

    def test_get_by_url(self, session, store):
        repo = StoreRepository(session)
        found = repo.get_by_url("https://www.mercadolivre.com.br")
        assert found is not None
        assert found.id == store.id

    def test_get_by_url_not_found(self, session):
        repo = StoreRepository(session)
        found = repo.get_by_url("https://inexistente.com")
        assert found is None


# ─────────────────────────────────────────────────────────────────────────────
class TestProductRepository:
    def test_create_product(self, session, store):
        repo = ProductRepository(session)
        p = repo.create_or_update(
            store_id=store.id,
            url="https://example.com/p/1",
            name="Produto Teste",
        )
        session.commit()
        assert p.id is not None
        assert p.name == "Produto Teste"

    def test_update_existing_product(self, session, product):
        repo = ProductRepository(session)
        updated = repo.create_or_update(
            store_id=product.store_id,
            url=product.url,
            name="Nome Atualizado",
        )
        session.commit()
        assert updated.id == product.id
        assert updated.name == "Nome Atualizado"

    def test_get_by_url(self, session, product):
        repo = ProductRepository(session)
        found = repo.get_by_url(product.url)
        assert found is not None
        assert found.id == product.id

    def test_get_all_active(self, session, product):
        repo = ProductRepository(session)
        products = repo.get_all_active()
        assert len(products) >= 1

    def test_get_all_active_filter_by_store(self, session, product, store):
        repo = ProductRepository(session)
        products = repo.get_all_active(store_id=store.id)
        assert all(p.store_id == store.id for p in products)

    def test_price_history_df_empty(self, session, product):
        repo = ProductRepository(session)
        df = repo.get_price_history_df(product.id, days=30)
        assert df.empty

    def test_price_history_df_with_records(self, session, product):
        price_repo = PriceRepository(session)
        for i in range(5):
            price_repo.add(product_id=product.id, price=100.0 + i)
        session.commit()

        prod_repo = ProductRepository(session)
        df = prod_repo.get_price_history_df(product.id, days=30)
        assert len(df) == 5
        assert "price" in df.columns


# ─────────────────────────────────────────────────────────────────────────────
class TestPriceRepository:
    def test_add_price(self, session, product):
        repo = PriceRepository(session)
        record = repo.add(product_id=product.id, price=299.90, in_stock=True)
        session.commit()
        assert record.id is not None
        assert record.price == pytest.approx(299.90)

    def test_get_min_price(self, session, product):
        repo = PriceRepository(session)
        for p in [200.0, 150.0, 180.0, 120.0]:
            repo.add(product_id=product.id, price=p)
        session.commit()
        assert repo.get_min_price(product.id) == pytest.approx(120.0)

    def test_get_max_price(self, session, product):
        repo = PriceRepository(session)
        for p in [200.0, 150.0, 250.0, 120.0]:
            repo.add(product_id=product.id, price=p)
        session.commit()
        assert repo.get_max_price(product.id) == pytest.approx(250.0)

    def test_get_avg_price(self, session, product):
        repo = PriceRepository(session)
        for p in [100.0, 200.0]:
            repo.add(product_id=product.id, price=p)
        session.commit()
        avg = repo.get_avg_price(product.id, days=30)
        assert avg == pytest.approx(150.0)

    def test_count_records(self, session, product):
        repo = PriceRepository(session)
        for _ in range(7):
            repo.add(product_id=product.id, price=99.0)
        session.commit()
        assert repo.count_records(product.id) == 7


# ─────────────────────────────────────────────────────────────────────────────
class TestAlertRepository:
    def test_create_alert(self, session, product):
        repo = AlertRepository(session)
        alert = repo.create(
            product_id=product.id,
            alert_type=AlertType.PRICE_DROP,
            title="Preço caiu",
            message="O preço caiu 15%.",
            current_price=85.0,
            previous_price=100.0,
            change_pct=-0.15,
        )
        session.commit()
        assert alert.id is not None
        assert alert.status == AlertStatus.PENDING

    def test_get_pending_alerts(self, session, product):
        repo = AlertRepository(session)
        repo.create(
            product_id=product.id,
            alert_type=AlertType.LOWEST_EVER,
            title="Mínimo",
            message="Mínimo histórico.",
        )
        session.commit()
        pending = repo.get_pending()
        assert len(pending) >= 1

    def test_mark_sent(self, session, product):
        repo = AlertRepository(session)
        alert = repo.create(
            product_id=product.id,
            alert_type=AlertType.PRICE_DROP,
            title="T",
            message="M",
        )
        session.commit()
        repo.mark_sent(alert.id)
        session.commit()

        from sqlalchemy import select
        from database.models import Alert
        updated = session.scalar(select(Alert).where(Alert.id == alert.id))
        assert updated.status == AlertStatus.SENT
        assert updated.sent_at is not None

    def test_was_alerted_recently_true(self, session, product):
        repo = AlertRepository(session)
        repo.create(
            product_id=product.id,
            alert_type=AlertType.PRICE_DROP,
            title="T",
            message="M",
        )
        session.commit()
        assert repo.was_alerted_recently(product.id, AlertType.PRICE_DROP, hours=24) is True

    def test_was_alerted_recently_false(self, session, product):
        repo = AlertRepository(session)
        # Sem alertas → não foi alertado recentemente
        assert repo.was_alerted_recently(product.id, AlertType.FAKE_PROMOTION, hours=24) is False
