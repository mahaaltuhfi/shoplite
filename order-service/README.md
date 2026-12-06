# ShopLite: Order Service

Places orders for ShopLite. Before saving an order it checks the user with the **User service**
and every product (and its stock) with the **Product service**. Orders are stored in this
service's own **PostgreSQL** database.

- Language: Python 3.14, FastAPI, SQLAlchemy, httpx
- Port: **5003**, service name **`order-service`**
- Owner: Victor

## API

| Method | Path | What it does |
|---|---|---|
| `POST` | `/orders` | Place an order (checks the user and the products first) |
| `GET` | `/orders/{id}` | One order with its items |
| `GET` | `/orders?user_id=u1` | Newest orders, optionally one user's (`limit`, default 50) |
| `GET` | `/health` | Liveness: the service is running |
| `GET` | `/ready` | Readiness: the database answers |
| `GET` | `/metrics` | Prometheus metrics |
| `GET` | `/docs` | Interactive API docs (Swagger UI) |

### Place an order

```http
POST /orders
Authorization: Bearer <token from the User service>   (optional, passed on to the User service)
Content-Type: application/json

{ "user_id": "u1", "items": [ { "product_id": "p1", "quantity": 2 } ] }
```

`201 Created`:

```json
{ "id": 1, "user_id": "u1", "status": "PLACED", "total": 25.0,
  "created_at": "2026-11-13T18:00:00Z",
  "items": [ { "product_id": "p1", "name": "Coffee mug", "unit_price": 12.5, "quantity": 2 } ] }
```

| Status | When |
|---|---|
| 201 | Order placed |
| 404 | The user or a product does not exist |
| 409 | Not enough stock (`Not enough stock for Coffee mug: 1 left, 2 requested`) |
| 401/403 | The User service refused the login token |
| 422 | Invalid request (no items, quantity below 1, missing user_id) |
| 503 | The User service, the Product service or the database is unavailable |

### How an order is placed

1. `GET /users/{user_id}` on the User service. 404 means the order is rejected.
2. `GET /products/{product_id}` on the Product service for each product. The **price comes from
   the Product service**, never from the customer. Stock below the quantity means 409.
3. `PUT /products/{product_id}` with the lowered `stock` for each product.
4. The order and its items are saved in one database transaction.

If step 3 or 4 fails, the service attempts to restore stock for updates it confirmed.
Failed restorations are logged for follow-up.

## Contract with the other services

| Service | Name and port | Endpoints the order service uses |
|---|---|---|
| User (Maha) | `user-service:5001` | `GET /users/{id}` returns the user JSON, 404 if not found |
| Product (Saheedat) | `product-service:5002` | `GET /products/{id}` returns `{ name, price, stock, ... }`, 404 if not found; `PUT /products/{id}` updates the product |

The names are the hostnames in Docker Compose and in Kubernetes (Kubernetes DNS is the
service discovery). Ids may be `id` or MongoDB's `_id`, and a wrapped object such as
`{"user": {...}}` or `{"data": {...}}` is also accepted.

The current User lookup and Product update routes do not enforce authentication.
Stock updates use absolute quantities, so concurrent orders can overwrite each other's updates.

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | none, 5432, orders, orders | PostgreSQL connection (password from a Secret) |
| `DATABASE_URL` | `sqlite:///./orders.db` | Used when `DB_HOST` is not set (local development only) |
| `USER_SERVICE_URL` | `http://user-service:5001` | User service address |
| `PRODUCT_SERVICE_URL` | `http://product-service:5002` | Product service address |
| `REQUEST_TIMEOUT_SECONDS` | `3` | Timeout for calls to the other services |
| `REDUCE_STOCK` | `true` | Lower the stock in the Product service when an order is placed |
| `LOG_LEVEL` | `INFO` | Log level |

## Run the tests

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
```

The tests use an in-memory database and fake User/Product services, so they need neither
PostgreSQL nor the other services.

## Run with Docker Compose

```bash
cd ..                    # repository root, if starting in order-service/
cp .env.example .env     # first run only; set the database passwords and JWT secret
docker compose up --build
```

Compose starts all three services and their databases. Register a user on port
5001 and create a product with stock on port 5002. Substitute the returned IDs
in this example. Send the numeric User Service ID as a JSON string.

```bash
curl -s -X POST localhost:5003/orders -H 'Content-Type: application/json' \
     -d '{"user_id":"1","items":[{"product_id":"REPLACE_WITH_PRODUCT_ID","quantity":2}]}'
curl -s 'http://localhost:5003/orders?user_id=1'
```

The image is a multi-stage build and runs as a non-root user (uid 10001).
