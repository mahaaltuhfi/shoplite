"""Test setup: an in-memory database and fake User/Product services (no network, no PostgreSQL)."""
import os

# Must be set before the app is imported: the database engine is created at import time.
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ.pop("DB_HOST", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.clients import UpstreamUnavailable  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app, get_upstream  # noqa: E402


class FakeUpstream:
    """Stands in for the User and Product services, following the agreed contract."""

    def __init__(self):
        self.users = {"u1": {"id": "u1", "name": "Ada", "email": "ada@example.com"}}
        self.products = {
            "p1": {"_id": "p1", "name": "Coffee mug", "price": 10.5, "stock": 5},
            "p2": {"_id": "p2", "name": "Notebook", "price": "2.00", "stock": 10},
        }
        self.down: set[str] = set()  # "user" and/or "product" to simulate an outage
        self.fail_stock_update_for: set[str] = set()
        self.stock_updates: list[tuple[str, int]] = []
        self.seen_authorization = None

    def get_user(self, user_id, authorization=None):
        self.seen_authorization = authorization
        if "user" in self.down:
            raise UpstreamUnavailable("User service", "ConnectError")
        return self.users.get(user_id)

    def get_product(self, product_id):
        if "product" in self.down:
            raise UpstreamUnavailable("Product service", "ConnectError")
        product = self.products.get(product_id)
        return dict(product) if product else None

    def set_stock(self, product_id, product, new_stock):
        if product_id in self.fail_stock_update_for:
            raise UpstreamUnavailable("Product service", "stock update returned 500")
        self.stock_updates.append((product_id, new_stock))
        self.products[product_id]["stock"] = new_stock


@pytest.fixture
def upstream():
    return FakeUpstream()


@pytest.fixture
def client(upstream):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    app.dependency_overrides[get_upstream] = lambda: upstream
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
