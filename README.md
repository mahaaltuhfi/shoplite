# ShopLite

ShopLite is a small online shop built as three microservices. Each service has one job, its own database and its own REST API. The services run in Docker, are deployed on Kubernetes, are tested and built by a GitHub Actions pipeline, and are monitored with Prometheus and Grafana.

This is our final project for the DevOps / Automation course.

| Member | Service | Other responsibilities |
|---|---|---|
| Maha Al-Tuhfi | User Service | GitHub repository, Docker Compose, CI/CD pipeline, README |
| Saheedat Abbas | Product Service | Kubernetes manifests, HPA, RBAC, Network Policies, rolling updates, architecture diagram |
| Victor Varon | Order Service | Integration with the other services, Prometheus and Grafana monitoring, smoke tests |

## Architecture

| Service | What it does | Stack | Database | Port |
|---|---|---|---|---|
| [User Service](user-service/README.md) | Registers users, logs them in, returns a profile | Python, Flask | PostgreSQL 16 | 5001 |
| [Product Service](product-service/README.md) | Manages the product catalogue and stock | Python, Flask | MongoDB 7 | 5002 |
| [Order Service](order-service/README.md) | Places orders after checking the user and the products | Python, FastAPI | PostgreSQL 16 | 5003 |

```mermaid
flowchart LR
    Client([Client / Postman]) --> US & PS & OS

    subgraph ShopLite
        US[User Service<br/>:5001]
        PS[Product Service<br/>:5002]
        OS[Order Service<br/>:5003]
    end

    US --> UDB[(PostgreSQL<br/>users)]
    PS --> PDB[(MongoDB<br/>products)]
    OS --> ODB[(PostgreSQL<br/>orders)]

    OS -- "GET /users/{id}" --> US
    OS -- "GET / PUT /products/{id}" --> PS

    PROM[Prometheus] -. scrapes /metrics .-> US & PS & OS
    GRAF[Grafana] --> PROM
```

When an order comes in, the Order Service asks the User Service whether the user exists, then asks the Product Service for each product's price and stock. If everything checks out, it lowers the stock and saves the order. The services reach each other by name (`user-service`, `product-service`), which Docker Compose and Kubernetes DNS resolve for them.

A more detailed Kubernetes diagram is in [docs/kubernetes.md](docs/kubernetes.md).

## Repository layout

| Folder or file | Contents |
|---|---|
| `user-service/` | User Service: Flask app, tests, Dockerfile |
| `product-service/` | Product Service: Flask app, tests, Dockerfile |
| `order-service/` | Order Service: FastAPI app, tests, Dockerfile |
| `k8s/` | Kubernetes manifests (namespace, services, HPA, RBAC, network policies) |
| `monitoring/` | Prometheus config and Grafana dashboards |
| `scripts/` | `smoke-orders.py`: end-to-end order test |
| `commerce-web/` | Read-only commerce portal that shows the monitoring figures |
| `docs/` | Kubernetes documentation and architecture diagram |
| `.github/workflows/` | CI/CD pipeline (GitHub Actions) |
| `docker-compose.yml` | Runs the three services and their databases |
| `compose.monitoring.yml` | Adds Prometheus and Grafana |
| `.env.example` | Template for local settings and passwords |

## Requirements

- Git
- Docker Desktop (with Kubernetes enabled, or Minikube)
- Python 3.12 or newer, only to run the tests outside Docker
- kubectl, for the Kubernetes deployment

## Run everything with Docker Compose

```bash
git clone https://github.com/mahaaltuhfi/shoplite.git
cd shoplite
cp .env.example .env            # Windows: copy .env.example .env
docker compose up --build
```

Edit `.env` and set your own passwords before the first run. The file is listed in `.gitignore` and is never committed.

Each service then answers its health check:

| Service | URL |
|---|---|
| User | http://localhost:5001/health |
| Product | http://localhost:5002/health |
| Order | http://localhost:5003/health (API docs at http://localhost:5003/docs) |

Stop everything with `docker compose down` (add `-v` to delete the database data as well).

### Try an order

```bash
# 1. Register a user
curl -X POST localhost:5001/users -H "Content-Type: application/json" \
     -d '{"name":"Maha","email":"maha@test.com","password":"123"}'

# 2. Add a product with stock
curl -X POST localhost:5002/products -H "Content-Type: application/json" \
     -d '{"name":"Coffee mug","price":12.5,"stock":5}'

# 3. Place an order (use the ids returned above; the user id is sent as a string)
curl -X POST localhost:5003/orders -H "Content-Type: application/json" \
     -d '{"user_id":"1","items":[{"product_id":"PRODUCT_ID","quantity":2}]}'
```

On Windows PowerShell, the same calls can be made with `Invoke-RestMethod`.

## Monitoring

Prometheus, Grafana and a small commerce portal run alongside the services:

```bash
docker compose -f docker-compose.yml -f compose.monitoring.yml up -d --build --wait
python scripts/smoke-orders.py --region EMEA
```

| Tool | URL | What it shows |
|---|---|---|
| Prometheus | http://localhost:9090/targets | Whether each service's `/metrics` endpoint is being scraped |
| Grafana | http://localhost:3000/d/shoplite-orders | The ShopLite Global Commerce dashboard: sales, orders today and this month, sales by region, latest purchases, stock levels, sold-out products, low-stock rejections and service status |
| Commerce portal | http://localhost:8088 | A read-only web page with the same figures: order activity, sales by market, latest purchases and inventory |

The figures come from Prometheus. Each service exposes `/metrics`, and a small exporter (`monitoring/retail.py`, the `retail-metrics` container) reads the orders database in read-only mode and publishes retail figures such as sales by region. Orders can carry an optional `region` (`AMER`, `EMEA` or `APAC`), and products an optional `category`.

The smoke test creates a user, a product and an order, and checks that the stock goes down and that an order with too little stock is rejected. The `--region` option is optional. See [monitoring/README.md](monitoring/README.md) for details.

## Kubernetes

All resources live in the `shoplite` namespace. The manifests are in `k8s/`:

| File | What it creates |
|---|---|
| `namespace.yaml` | The `shoplite` namespace |
| `user-service.yaml` | User Service (2 replicas, NodePort 30001), PostgreSQL, Secret |
| `product-service.yaml` | Product Service (NodePort 30002), MongoDB with a 1Gi volume, Secret |
| `product-hpa.yaml` | Horizontal Pod Autoscaler: 2 to 5 Product Service pods at 50% CPU |
| `rbac.yaml` | A read-only viewer account and a Product Service account with no permissions |
| `network-policies.yaml` | Only the Product Service can reach MongoDB |

Deploy:

```bash
docker build -t user-service:1.0 ./user-service
docker build -t product-service:1.1 ./product-service
# Minikube only: minikube image load user-service:1.0 product-service:1.1

kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/
kubectl get pods,svc,hpa -n shoplite
```

Every Deployment has readiness and liveness probes on `/health`. The Product Service uses a rolling update strategy (`maxSurge: 1`, `maxUnavailable: 0`), so new versions roll out with no downtime and can be rolled back with `kubectl rollout undo`.

Network Policies need a CNI that enforces them, such as Calico (`minikube start --cni=calico`). The HPA needs metrics-server. The full guide, including the load test and the RBAC and network policy tests, is in [docs/kubernetes.md](docs/kubernetes.md).

## CI/CD

The pipeline in [.github/workflows/ci.yml](.github/workflows/ci.yml) runs on every push and pull request to `main`:

1. **Test**: installs each service's requirements and runs its tests with pytest. The three services run in parallel.
2. **Build**: if every test passes, builds the Docker image of each service, tagged with the commit SHA.

Results are on the [Actions tab](https://github.com/mahaaltuhfi/shoplite/actions).

## Tests

| Service | Tests | Run locally |
|---|---|---|
| User Service | 8 | `cd user-service && pip install -r requirements-dev.txt && pytest -v` |
| Product Service | 10 | `cd product-service && pip install -r requirements.txt && pytest -v` |
| Order Service | 17 | `cd order-service && pip install -r requirements-dev.txt && pytest -v` |

None of the unit tests need a real database: they use in-memory databases or mocks. The end-to-end flow across all three services is covered by `scripts/smoke-orders.py`.

## Configuration

Local settings live in `.env`, created from `.env.example`:

| Variable | Used by |
|---|---|
| `USER_DB_USER`, `USER_DB_PASSWORD` | User Service and its database |
| `JWT_SECRET` | User Service, to sign login tokens |
| `ORDER_DB_USER`, `ORDER_DB_PASSWORD` | Order Service and its database |

In Kubernetes the same values come from Secrets.

## Project status

| Area | Status |
|---|---|
| Three microservices with their own databases | Done |
| Dockerfiles (multi-stage, non-root) and Docker Compose | Done |
| Kubernetes: Deployments, Services, Secrets, probes | Done for the User and Product services |
| HPA, RBAC, Network Policies, rolling update and rollback | Done (Product Service) |
| Unit tests (35 in total) and end-to-end smoke test | Done |
| CI pipeline: test and build on every push | Done |
| Prometheus metrics and Grafana dashboard | Done |
| Centralized logging (ELK or Fluentd) | Not done: logs are read with `docker compose logs` and `kubectl logs` |
| Automatic deployment from the pipeline to the cluster | Not done: deployment uses `kubectl apply` |
| Order Service on Kubernetes | Not done: runs in Docker Compose |

## Problems we ran into

| Problem | Fix |
|---|---|
| The User Service crashed in Docker with `No module named 'psycopg'` | SQLAlchemy 2.1 defaults to the psycopg 3 driver; the connection string now uses `postgresql+psycopg2://` |
| `docker` and `kubectl` could not connect | Docker Desktop has to be running first |
| `git pull` refused to merge | An outdated local change to `docker-compose.yml`; discarded it with `git restore` and pulled again |
| A teammate could not push | The GitHub invitation had expired; a new one was sent |
