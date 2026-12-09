"""Placing an order: check the user, check every product and its stock, lower the stock, save."""
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from .clients import Upstream, UpstreamUnavailable
from .models import Order, OrderItem
from .schemas import OrderIn

log = logging.getLogger("order-service.orders")
CENT = Decimal("0.01")


class OrderRejected(Exception):
    """The order cannot be placed. `status` is the HTTP status to return, `reason` a short metric label."""

    def __init__(self, status: int, reason: str, message: str):
        super().__init__(message)
        self.status = status
        self.reason = reason
        self.message = message


@dataclass
class Line:
    product_id: str
    name: str
    unit_price: Decimal
    quantity: int
    product: dict
    stock: int | None  # None when the Product service does not track stock for this product


def _price(product: dict, product_id: str) -> Decimal:
    try:
        price = Decimal(str(product["price"])).quantize(CENT)
    except (KeyError, InvalidOperation, TypeError, ValueError) as exc:
        raise UpstreamUnavailable("Product service", f"product {product_id} has no valid price") from exc
    if price < 0:
        raise UpstreamUnavailable("Product service", f"product {product_id} has a negative price")
    return price


def _stock(product: dict) -> int | None:
    value = product.get("stock")
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def place_order(
    db: Session, upstream: Upstream, order_in: OrderIn, *, authorization: str | None = None, reduce_stock: bool = True
) -> Order:
    # 1. The user must exist. The caller's login token, if any, is passed on to the User service.
    if upstream.get_user(order_in.user_id, authorization) is None:
        raise OrderRejected(404, "user_not_found", f"User {order_in.user_id} not found")

    # 2. The same product listed twice counts as one line.
    wanted: dict[str, int] = {}
    for item in order_in.items:
        wanted[item.product_id] = wanted.get(item.product_id, 0) + item.quantity

    # 3. Every product must exist and have enough stock. Prices always come from the Product service.
    lines: list[Line] = []
    for product_id, quantity in wanted.items():
        product = upstream.get_product(product_id)
        if product is None:
            raise OrderRejected(404, "product_not_found", f"Product {product_id} not found")
        name = str(product.get("name") or product_id)
        stock = _stock(product)
        if stock is not None and stock < quantity:
            raise OrderRejected(409, "not_enough_stock", f"Not enough stock for {name}: {stock} left, {quantity} requested")
        lines.append(Line(product_id, name, _price(product, product_id), quantity, product, stock))

    # 4. Lower the stock, then save the order. If anything fails, put the stock back and save nothing.
    lowered: list[Line] = []
    try:
        if reduce_stock:
            for line in lines:
                if line.stock is None:
                    continue
                upstream.set_stock(line.product_id, line.product, line.stock - line.quantity)
                lowered.append(line)
        order = Order(
            region=order_in.region,
            user_id=order_in.user_id,
            status="PLACED",
            total=sum((line.unit_price * line.quantity for line in lines), Decimal("0")).quantize(CENT),
            items=[
                OrderItem(product_id=line.product_id, name=line.name, unit_price=line.unit_price, quantity=line.quantity)
                for line in lines
            ],
        )
        db.add(order)
        db.flush()
        db.refresh(order)
        db.commit()
    except Exception:
        db.rollback()
        for line in reversed(lowered):
            try:
                upstream.set_stock(line.product_id, line.product, line.stock)
            except Exception:  # noqa: BLE001 - keep restoring the others, and leave a trace in the log
                log.exception("Could not put back the stock of product %s", line.product_id)
        raise

    log.info("Order %s placed for user %s: %s line(s), total %s", order.id, order.user_id, len(lines), order.total)
    return order
