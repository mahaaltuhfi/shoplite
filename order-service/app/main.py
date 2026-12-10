"""ShopLite order service: places orders after checking the user and the products."""
import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from prometheus_client import Counter
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from .clients import Upstream, UpstreamAuthError, UpstreamUnavailable
from .config import settings
from .db import Base, engine, get_db
from .models import Order
from .orders import OrderRejected, place_order
from .schemas import OrderIn, OrderOut

logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("order-service")

ORDERS_PLACED = Counter("shoplite_orders_placed_total", "Orders placed")
ORDERS_REJECTED = Counter("shoplite_orders_rejected_total", "Orders not placed, by reason", ["reason"])


def create_tables(attempts: int = 30, delay: float = 2.0) -> None:
    """Create the tables, waiting for the database (it may start after this service)."""
    for attempt in range(1, attempts + 1):
        try:
            Base.metadata.create_all(engine)
            with engine.begin() as conn:
                if "region" not in {col["name"] for col in inspect(conn).get_columns("orders")}:
                    guard = "IF NOT EXISTS " if conn.dialect.name == "postgresql" else ""
                    conn.execute(text(f"ALTER TABLE orders ADD COLUMN {guard}region VARCHAR(4)"))
            return
        except OperationalError as exc:
            if attempt == attempts:
                raise
            log.warning("Database not ready (attempt %s/%s): %s", attempt, attempts, exc.orig)
            time.sleep(delay)


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    app.state.upstream = Upstream(settings.user_service_url, settings.product_service_url, settings.request_timeout)
    log.info("Ready. Users: %s  Products: %s", settings.user_service_url, settings.product_service_url)
    yield
    app.state.upstream.close()


app = FastAPI(
    title="ShopLite Order Service",
    version="1.0.0",
    description="Places orders after checking the user (User service) and the products (Product service).",
    lifespan=lifespan,
)
Instrumentator().instrument(app).expose(app, include_in_schema=False)  # GET /metrics for Prometheus


def get_upstream(request: Request) -> Upstream:
    return request.app.state.upstream


@app.get("/health", tags=["health"])
def health():
    """Liveness: the service is running."""
    return {"status": "ok", "service": "order-service"}


@app.get("/ready", tags=["health"])
def ready(db: Session = Depends(get_db)):
    """Readiness: the database answers."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Order database unavailable") from exc
    return {"status": "ready"}


@app.post("/orders", response_model=OrderOut, status_code=201, tags=["orders"])
def create_order(
    order_in: OrderIn,
    db: Session = Depends(get_db),
    upstream: Upstream = Depends(get_upstream),
    authorization: str | None = Header(default=None),
):
    """Place an order. The user and every product are checked first; prices come from the Product service."""
    try:
        order = place_order(db, upstream, order_in, authorization=authorization, reduce_stock=settings.reduce_stock)
    except OrderRejected as exc:
        ORDERS_REJECTED.labels(exc.reason).inc()
        raise HTTPException(exc.status, exc.message) from exc
    except UpstreamAuthError as exc:
        ORDERS_REJECTED.labels("not_authorized").inc()
        raise HTTPException(exc.status, f"{exc.service} did not accept the login token") from exc
    except UpstreamUnavailable as exc:
        ORDERS_REJECTED.labels("service_unavailable").inc()
        raise HTTPException(503, str(exc)) from exc
    except SQLAlchemyError as exc:
        ORDERS_REJECTED.labels("database_error").inc()
        log.exception("Saving the order failed")
        raise HTTPException(503, "Order database unavailable") from exc
    ORDERS_PLACED.inc()
    return order


@app.get("/orders/{order_id}", response_model=OrderOut, tags=["orders"])
def get_order(order_id: int, db: Session = Depends(get_db)):
    """One order with its items."""
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, f"Order {order_id} not found")
    return order


@app.get("/orders", response_model=list[OrderOut], tags=["orders"])
def list_orders(
    user_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """The newest orders, optionally only one user's."""
    stmt = select(Order).order_by(Order.id.desc()).limit(limit)
    if user_id:
        stmt = stmt.where(Order.user_id == user_id)
    return db.scalars(stmt).all()
